from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from http import HTTPStatus
from types import SimpleNamespace
from typing import Final

import anyio
import httpx2
import pytest
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.candles.models import Candle
from app.candles.service import save_candles
from app.candles.types import MINUTE_LENGTH
from app.core.channel_listener import ChannelListener
from app.core.db import create_database_session_factory, open_database_engine
from app.core.time import UtcDateTime, to_utc
from app.core.valkey import create_valkey_client
from app.instruments.binance.client import BinanceClients, create_binance_clients
from app.instruments.crud import insert_or_reactivate_instrument_unless_active, select_active_instrument_summaries, update_load_problem
from app.instruments.jobs import CandleWorker, _seconds_until_next_update, run_candle_jobs
from app.instruments.models import Instrument, LoadProblem, Market
from app.instruments.types import COINS_CHANGED_CHANNEL
from app.instruments.worker_signals import worker_is_running
from tests.instruments.fake_binance_stream import FakeBinanceStream
from tests.support.channels import hear
from tests.support.fake_binance import FakeBinance, milliseconds
from tests.support.helpers import UNREACHABLE_DATABASE_URL, UNREACHABLE_VALKEY_URL
from tests.support.instruments import add_usdt_instrument
from tests.support.minute_candles import minute_candle

pytestmark = pytest.mark.anyio

# The recorded candles that `fake_binance` serves, for every symbol.
FIRST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 12, 20, tzinfo=UTC))
NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
FIVE_MINUTES_EARLIER: Final = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
AT_THE_RECORDED_END: Final = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
IN_BINANCES_GAP: Final = to_utc(datetime(2023, 3, 24, 13, 0, tzinfo=UTC))
PAGE_SIZE: Final = 10
MAX_POLLS: Final = 500
SECONDS_BETWEEN_POLLS: Final = 0.01

type BeforeAnswering = Callable[[httpx2.Request], Awaitable[None] | None]


@pytest.fixture(autouse=True)
def small_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.instruments.binance.client.MAX_CANDLES_PER_PAGE", PAGE_SIZE)
    monkeypatch.setattr("app.instruments.jobs.MAX_CANDLES_PER_PAGE", PAGE_SIZE)


@pytest.fixture
def worker(
    turn_taking_session_factory: async_sessionmaker[AsyncSession], binance_http_client: httpx2.AsyncClient, valkey_client: Redis
) -> CandleWorker:
    return CandleWorker(turn_taking_session_factory, create_binance_clients(binance_http_client), valkey_client)


@pytest.fixture
async def new_instrument(database_session: AsyncSession) -> Instrument:
    """BTCUSDT, just added."""
    return await add_usdt_instrument(database_session, "BTC", Market.PERP, is_ready=False)


async def test_a_first_load_saves_everything_and_makes_the_instrument_ready(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    """Also crosses Binance's own gap, which must not look like the end."""
    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)
    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)


@pytest.mark.parametrize("symbol_ending", ["", "GONE"], ids=["saved", "not trading"])
async def test_the_open_charts_are_told_about_an_update(
    database_session: AsyncSession, worker: CandleWorker, new_instrument: Instrument, channel_listener: ChannelListener, symbol_ending: str
) -> None:
    new_instrument.symbol += symbol_ending
    await database_session.commit()

    with channel_listener.watch() as channel_watch:
        channel_watch.set_channels(frozenset({COINS_CHANGED_CHANNEL}))

        await worker.update_all_instruments()

        assert COINS_CHANGED_CHANNEL in await hear(channel_watch)


@pytest.mark.usefixtures("new_instrument")
async def test_a_first_load_starts_five_years_before_binances_time(fake_binance: FakeBinance, worker: CandleWorker) -> None:
    """Counted as 5 times 365 days."""
    await worker.update_all_instruments()

    five_years_earlier = to_utc(datetime(2018, 3, 25, 14, 19, tzinfo=UTC))
    assert _start_times(fake_binance)[0] == milliseconds(five_years_earlier)


async def test_a_stopped_load_continues_where_it_stopped(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    with anyio.CancelScope() as cancel_scope:
        fake_binance.before_answering = _at_candle_request(fake_binance, 2, cancel_scope.cancel)
        await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:PAGE_SIZE]
    assert await _is_ready_and_problem(database_session, new_instrument) == (False, None)
    fake_binance.before_answering = None
    fake_binance.requests.clear()

    await worker.update_all_instruments()

    assert _start_times(fake_binance)[0] == _open_times(fake_binance)[PAGE_SIZE]
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


async def test_a_ready_instrument_only_catches_up(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = FIVE_MINUTES_EARLIER
    await worker.update_all_instruments()
    fake_binance.requests.clear()

    fake_binance.now = AT_THE_RECORDED_END
    await worker.update_all_instruments()

    first_missing_minute = to_utc(datetime(2023, 3, 24, 14, 15, tzinfo=UTC))
    assert _start_times(fake_binance) == [milliseconds(first_missing_minute)]
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


async def test_an_instrument_one_minute_behind_gets_that_minute(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = AT_THE_RECORDED_END - MINUTE_LENGTH
    await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:-1]

    fake_binance.now = AT_THE_RECORDED_END
    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


@pytest.mark.parametrize("market", list(Market))
async def test_an_instrument_that_is_up_to_date_asks_for_no_candles(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, market: Market
) -> None:
    """Futures would refuse a start after the end."""
    await add_usdt_instrument(database_session, "BTC", market, is_ready=False)
    await worker.update_all_instruments()
    fake_binance.requests.clear()

    await worker.update_all_instruments()

    assert _endpoints(fake_binance) == ["exchangeInfo", "time"]


async def test_minutes_that_finish_during_a_long_load_are_saved_before_it_is_ready(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = FIVE_MINUTES_EARLIER

    def let_time_pass() -> None:
        fake_binance.now = AT_THE_RECORDED_END

    fake_binance.before_answering = _at_candle_request(fake_binance, 1, let_time_pass)

    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)
    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)
    # The time is only asked for again at the end, and only after a long load.
    assert _endpoints(fake_binance) == ["exchangeInfo", "time", "klines", "klines", "klines", "klines", "time", "klines"]


async def test_a_load_of_exactly_one_page_counts_as_long(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = FIRST_OPEN_TIME + (PAGE_SIZE + 1) * MINUTE_LENGTH

    def let_two_minutes_pass() -> None:
        fake_binance.now += 2 * MINUTE_LENGTH

    fake_binance.before_answering = _at_candle_request(fake_binance, 1, let_two_minutes_pass)

    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[: PAGE_SIZE + 2]


async def test_a_minute_that_ends_during_a_page_waits_for_the_next_update(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    """Or it could be saved half built."""
    fake_binance.now = FIVE_MINUTES_EARLIER
    await worker.update_all_instruments()
    fake_binance.now += MINUTE_LENGTH
    fake_binance.requests.clear()

    def let_time_pass() -> None:
        fake_binance.now = AT_THE_RECORDED_END

    fake_binance.before_answering = _at_candle_request(fake_binance, 1, let_time_pass)

    await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:-4]

    await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


async def test_an_instrument_without_a_finished_candle_is_not_ready(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = FIRST_OPEN_TIME

    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == []
    assert await _is_ready_and_problem(database_session, new_instrument) == (False, None)


async def test_a_gap_at_binance_right_now_does_not_keep_an_instrument_from_being_ready(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = IN_BINANCES_GAP

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)


async def test_after_a_gap_at_the_end_of_a_load_the_next_update_gets_the_rest(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    """The gap ends while the third page, which is empty, is on its way."""
    fake_binance.now = IN_BINANCES_GAP

    def let_the_gap_end() -> None:
        fake_binance.now = AT_THE_RECORDED_END

    fake_binance.before_answering = _at_candle_request(fake_binance, 3, let_the_gap_end)

    await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:20]
    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)

    await worker.update_all_instruments()
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


@pytest.mark.parametrize("base_asset", ["NOPE", "FTT"], ids=["unknown", "stopped"])
async def test_an_instrument_that_is_not_trading_is_noted_and_not_loaded(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, base_asset: str
) -> None:
    instrument = await add_usdt_instrument(database_session, base_asset, Market.PERP, is_ready=False)

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, instrument) == (False, LoadProblem.NOT_TRADING)
    assert fake_binance.candle_requests() == []


async def test_an_instrument_that_stopped_trading_keeps_its_candles_and_stays_ready(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    fake_binance.now = FIVE_MINUTES_EARLIER
    await worker.update_all_instruments()
    saved_before = await _saved_open_times(database_session, new_instrument)

    fake_binance.now = AT_THE_RECORDED_END
    stopped_symbol = {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "SETTLING", "contractType": "PERPETUAL"}
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [stopped_symbol]})]
    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == saved_before
    assert await _is_ready_and_problem(database_session, new_instrument) == (True, LoadProblem.NOT_TRADING)


async def test_an_impossible_candle_is_noted_and_none_of_its_page_is_saved(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    """So the hole is at the end, and the next update finds it."""
    fake_binance.rows[25][2] = "1.00000000"

    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:20]
    assert await _is_ready_and_problem(database_session, new_instrument) == (False, LoadProblem.FAILED)


async def test_the_first_saved_page_clears_the_problem(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    await update_load_problem(database_session, new_instrument.id, LoadProblem.FAILED)
    await database_session.commit()

    with anyio.CancelScope() as cancel_scope:
        fake_binance.before_answering = _at_candle_request(fake_binance, 2, cancel_scope.cancel)
        await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (False, None)


async def test_a_problem_is_cleared_also_when_no_candle_was_missing(
    database_session: AsyncSession, worker: CandleWorker, new_instrument: Instrument
) -> None:
    await worker.update_all_instruments()
    await update_load_problem(database_session, new_instrument.id, LoadProblem.FAILED)
    await database_session.commit()

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)


@pytest.mark.usefixtures("new_instrument")
async def test_no_transaction_is_open_during_a_request(
    database_connection: AsyncConnection, fake_binance: FakeBinance, worker: CandleWorker
) -> None:
    """A session of the test's factory opens a savepoint, so an open one shows as a nested transaction."""
    was_open_during_request = []

    def look_for_a_transaction(_request: httpx2.Request) -> None:
        was_open_during_request.append(database_connection.in_nested_transaction())

    fake_binance.before_answering = look_for_a_transaction

    await worker.update_all_instruments()

    assert was_open_during_request
    assert not any(was_open_during_request)


async def test_removing_an_instrument_stops_its_load(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    async def remove() -> None:
        new_instrument.is_active = False
        await database_session.commit()

    fake_binance.before_answering = _at_candle_request(fake_binance, 2, remove)

    await worker.update_all_instruments()

    assert len(fake_binance.candle_requests()) == 2
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)[:PAGE_SIZE]
    assert await _is_ready_and_problem(database_session, new_instrument) == (False, None)


async def test_removing_and_adding_during_a_load_still_ends_complete(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    async def remove_and_add() -> None:
        new_instrument.is_active = False
        await database_session.commit()
        await insert_or_reactivate_instrument_unless_active(
            database_session, symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", market=Market.PERP
        )
        await database_session.commit()

    fake_binance.before_answering = _at_candle_request(fake_binance, 2, remove_and_add)

    await worker.update_all_instruments()

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)
    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)


async def test_a_removed_instrument_gets_no_update(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    new_instrument.is_active = False
    await database_session.commit()

    await worker.update_all_instruments()

    assert fake_binance.requests == []


@pytest.mark.usefixtures("new_instrument")
async def test_an_instrument_that_is_already_loading_is_not_started_again(fake_binance: FakeBinance, worker: CandleWorker) -> None:
    request_counts: list[int] = []

    async def update_again() -> None:
        # Compared after the load, since the worker would log a failure in here and go on.
        request_counts.append(len(fake_binance.requests))
        await worker.update_all_instruments()
        request_counts.append(len(fake_binance.requests))

    fake_binance.before_answering = _at_candle_request(fake_binance, 2, update_again)

    await worker.update_all_instruments()

    [count_before, count_after] = request_counts
    assert count_after == count_before
    assert len(_start_times(fake_binance)) == len(set(_start_times(fake_binance)))


async def test_two_updates_at_the_same_moment_load_an_instrument_once(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    """Both ask about the market before either has started the load."""
    both_asked = anyio.Event()

    async def wait_until_both_asked(request: httpx2.Request) -> None:
        if not request.url.path.endswith("/time"):
            return

        time_requests = [request for request in fake_binance.requests if request.url.path.endswith("/time")]
        if len(time_requests) == 2:
            both_asked.set()
        await both_asked.wait()

    fake_binance.before_answering = wait_until_both_asked

    with anyio.fail_after(5):
        async with anyio.create_task_group() as task_group:
            task_group.start_soon(worker.update_all_instruments)
            task_group.start_soon(worker.update_all_instruments)

    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)
    assert len(_start_times(fake_binance)) == len(set(_start_times(fake_binance)))


async def test_a_ready_instrument_does_not_wait_for_a_new_one(
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    worker: CandleWorker,
    turn_taking_session_factory: async_sessionmaker[AsyncSession],
    new_instrument: Instrument,
) -> None:
    ready_instrument = await add_usdt_instrument(database_session, "TSLA", Market.PERP)
    await save_candles(database_session, ready_instrument.id, [minute_candle(FIRST_OPEN_TIME)])
    await database_session.commit()
    ready_one_caught_up = anyio.Event()
    fake_binance.before_answering = _hold_back_candles_of(new_instrument, until=ready_one_caught_up)

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(worker.update_all_instruments)
        await _wait_until_caught_up(turn_taking_session_factory, ready_instrument)
        ready_one_caught_up.set()


async def test_one_failing_instrument_does_not_stop_the_others(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument
) -> None:
    next_instrument = await add_usdt_instrument(database_session, "TSLA", Market.PERP, is_ready=False)
    fake_binance.before_answering = _at_candle_request(fake_binance, 1, lambda: fake_binance.failures.append(httpx2.Response(503)))

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (False, LoadProblem.FAILED)
    assert await _is_ready_and_problem(database_session, next_instrument) == (True, None)


async def test_a_problem_that_cannot_be_saved_does_not_stop_the_others(
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    worker: CandleWorker,
    monkeypatch: pytest.MonkeyPatch,
    new_instrument: Instrument,
) -> None:
    """Such as when Postgres stops answering."""
    stopped_instrument = await add_usdt_instrument(database_session, "FTT", Market.PERP, is_ready=False)

    async def fail_in_postgres(_session: AsyncSession, _instrument_id: int, load_problem: LoadProblem | None) -> None:
        if load_problem is not None:
            raise OperationalError(None, None, Exception("connection lost"))

    monkeypatch.setattr("app.instruments.crud.update_load_problem", fail_in_postgres)

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, stopped_instrument) == (False, None)
    assert await _saved_open_times(database_session, new_instrument) == _open_times(fake_binance)


@pytest.mark.parametrize("endpoint", ["exchangeInfo", "time"])
async def test_an_outage_at_binance_is_not_noted_and_the_next_update_works(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker, new_instrument: Instrument, endpoint: str
) -> None:
    def fail(request: httpx2.Request) -> None:
        if request.url.path.endswith(endpoint):
            raise httpx2.ConnectError("refused")

    fake_binance.before_answering = fail

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (False, None)

    fake_binance.before_answering = None
    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, new_instrument) == (True, None)


async def test_a_failing_market_does_not_hide_that_an_instrument_stopped_trading(
    database_session: AsyncSession, fake_binance: FakeBinance, worker: CandleWorker
) -> None:
    """Also if another update found that out while this one was asking."""
    stopped_instrument = await add_usdt_instrument(database_session, "FTT", Market.PERP, is_ready=False)

    async def fail_after_the_other_update(_request: httpx2.Request) -> None:
        await update_load_problem(database_session, stopped_instrument.id, LoadProblem.NOT_TRADING)
        await database_session.commit()
        raise httpx2.ConnectError("refused")

    fake_binance.before_answering = fail_after_the_other_update

    await worker.update_all_instruments()

    assert await _is_ready_and_problem(database_session, stopped_instrument) == (False, LoadProblem.NOT_TRADING)


async def test_an_added_instrument_starts_after_the_next_minute_while_another_is_still_loading(
    fake_binance: FakeBinance,
    worker: CandleWorker,
    turn_taking_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
    new_instrument: Instrument,
) -> None:
    next_minute, minute_that_never_comes = anyio.Event(), anyio.Event()
    minutes = iter([next_minute, minute_that_never_comes])

    async def wait_for_the_next_minute(_seconds: float) -> None:
        await next(minutes).wait()

    monkeypatch.setattr("app.instruments.jobs.sleep", wait_for_the_next_minute)
    fake_binance.before_answering = _hold_back_candles_of(new_instrument, until=anyio.Event())

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(worker.run)
        await _wait_until(lambda: len(fake_binance.candle_requests()) == 1)
        async with turn_taking_session_factory() as database_session:
            added_instrument = await add_usdt_instrument(database_session, "TSLA", Market.PERP, is_ready=False)
        next_minute.set()

        await _wait_until_caught_up(turn_taking_session_factory, added_instrument)
        task_group.cancel_scope.cancel()


async def test_it_updates_everything_at_the_start_and_after_every_minute(
    worker: CandleWorker, valkey_client: Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also while an earlier update is still busy."""
    clock = iter(
        [
            datetime(2026, 12, 1, 14, 20, 45, tzinfo=UTC),
            datetime(2026, 12, 1, 14, 21, 2, tzinfo=UTC),
            datetime(2026, 12, 1, 14, 22, 2, tzinfo=UTC),
        ]
    )
    waits: list[float] = []
    updates: list[str] = []

    async def start_an_endless_update() -> None:
        updates.append("all instruments")
        await anyio.sleep_forever()

    async def let_two_minutes_pass(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 3:
            await anyio.sleep_forever()

    monkeypatch.setattr(worker, "update_all_instruments", start_an_endless_update)
    monkeypatch.setattr("app.instruments.jobs.sleep", let_two_minutes_pass)
    monkeypatch.setattr("app.instruments.jobs.datetime", SimpleNamespace(now=lambda _time_zone: next(clock)))

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(worker.run)
        await _wait_until(lambda: len(waits) == 3)
        await anyio.wait_all_tasks_blocked()
        task_group.cancel_scope.cancel()

    assert len(updates) == 3
    assert waits == [17, 60, 60]
    assert await worker_is_running(valkey_client)


@pytest.mark.parametrize(
    ("now", "seconds"),
    [
        (datetime(2026, 12, 1, 14, 20, 45, tzinfo=UTC), 17),
        (datetime(2026, 12, 1, 14, 20, 0, tzinfo=UTC), 62),
        (datetime(2026, 12, 1, 14, 20, 2, 500_000, tzinfo=UTC), 59.5),
    ],
    ids=str,
)
def test_the_next_update_is_two_seconds_after_the_next_minute(now: datetime, seconds: float) -> None:
    assert _seconds_until_next_update(to_utc(now)) == seconds


async def test_it_goes_on_without_valkey(
    fake_binance: FakeBinance, turn_taking_session_factory: async_sessionmaker[AsyncSession], new_instrument: Instrument
) -> None:
    async with (
        create_valkey_client(UNREACHABLE_VALKEY_URL) as unreachable_client,
        fake_binance.open_http_client() as http_client,
        anyio.create_task_group() as task_group,
    ):
        worker = CandleWorker(turn_taking_session_factory, create_binance_clients(http_client), unreachable_client)
        task_group.start_soon(worker.run)
        await _wait_until_caught_up(turn_taking_session_factory, new_instrument)
        task_group.cancel_scope.cancel()


async def test_it_goes_on_without_postgres(
    fake_binance: FakeBinance, valkey_client: Redis, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def let_a_minute_pass(_seconds: float) -> None:
        await anyio.sleep(SECONDS_BETWEEN_POLLS)

    monkeypatch.setattr("app.instruments.jobs.sleep", let_a_minute_pass)

    async with (
        open_database_engine(UNREACHABLE_DATABASE_URL) as database_engine,
        fake_binance.open_http_client() as http_client,
        anyio.create_task_group() as task_group,
    ):
        worker = CandleWorker(create_database_session_factory(database_engine), create_binance_clients(http_client), valkey_client)
        task_group.start_soon(worker.run)
        await _wait_until(lambda: caplog.text.count("update_failed") >= 2)
        task_group.cancel_scope.cancel()


async def test_a_failing_feed_does_not_stop_the_worker(
    binance_http_client: httpx2.AsyncClient,
    fake_stream: FakeBinanceStream,
    turn_taking_session_factory: async_sessionmaker[AsyncSession],
    valkey_client: Redis,
    new_instrument: Instrument,
) -> None:
    fake_stream.refusals = [(HTTPStatus.SERVICE_UNAVAILABLE, {})] * 100

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(run_candle_jobs, turn_taking_session_factory, binance_http_client, valkey_client)
        await _wait_until(lambda: len(fake_stream.refusals) < 100)
        await _wait_until_caught_up(turn_taking_session_factory, new_instrument)
        task_group.cancel_scope.cancel()


@pytest.mark.usefixtures("fake_stream", "new_instrument")
async def test_the_worker_and_the_feed_share_binances_limit(
    fake_binance: FakeBinance,
    turn_taking_session_factory: async_sessionmaker[AsyncSession],
    valkey_client: Redis,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_clients: list[BinanceClients] = []

    def note_clients(http_client: httpx2.AsyncClient) -> BinanceClients:
        created_clients.append(create_binance_clients(http_client))
        return created_clients[-1]

    monkeypatch.setattr("app.instruments.jobs.create_binance_clients", note_clients)

    async with fake_binance.open_http_client() as http_client, anyio.create_task_group() as task_group:
        task_group.start_soon(run_candle_jobs, turn_taking_session_factory, http_client, valkey_client)
        # The feed's request is the one without a start.
        await _wait_until(lambda: {"startTime" in request.url.params for request in fake_binance.candle_requests()} == {True, False})
        task_group.cancel_scope.cancel()

    assert len(created_clients) == 1


def _at_candle_request(fake_binance: FakeBinance, number: int, action: Callable[[], Awaitable[None] | None]) -> BeforeAnswering:
    """Do something once, while the numbered request for candles is on its way."""

    def act_on_that_request(request: httpx2.Request) -> Awaitable[None] | None:
        is_candle_request = request.url.path.endswith("/klines")
        return action() if is_candle_request and len(fake_binance.candle_requests()) == number else None

    return act_on_that_request


def _hold_back_candles_of(instrument: Instrument, *, until: anyio.Event) -> BeforeAnswering:
    async def hold_back(request: httpx2.Request) -> None:
        if request.url.params.get("symbol") == instrument.symbol:
            await until.wait()

    return hold_back


async def _wait_until(is_true: Callable[[], bool]) -> None:
    for _ in range(MAX_POLLS):
        if is_true():
            return
        await anyio.sleep(SECONDS_BETWEEN_POLLS)

    pytest.fail("it never happened")


async def _wait_until_caught_up(database_session_factory: async_sessionmaker[AsyncSession], instrument: Instrument) -> None:
    """Takes turns with the worker, so it is fine while that runs."""
    for _ in range(MAX_POLLS):
        async with database_session_factory() as database_session:
            [summary] = [summary for summary in await select_active_instrument_summaries(database_session) if summary.id == instrument.id]
        if summary.is_ready and summary.newest_open_time == NEWEST_OPEN_TIME:
            return
        await anyio.sleep(SECONDS_BETWEEN_POLLS)

    pytest.fail(f"{instrument.symbol} never caught up")


def _endpoints(fake_binance: FakeBinance) -> list[str]:
    return [request.url.path.rsplit("/")[-1] for request in fake_binance.requests]


def _start_times(fake_binance: FakeBinance) -> list[int]:
    return [int(request.url.params["startTime"]) for request in fake_binance.candle_requests()]


def _open_times(fake_binance: FakeBinance) -> list[int]:
    return [int(row[0]) for row in fake_binance.rows]


async def _saved_open_times(database_session: AsyncSession, instrument: Instrument) -> list[int]:
    """In Binance's milliseconds, oldest first."""
    statement = select(Candle.open_time).where(Candle.instrument_id == instrument.id).order_by(Candle.open_time)
    open_times: list[UtcDateTime] = list(await database_session.scalars(statement))
    return [milliseconds(open_time) for open_time in open_times]


async def _is_ready_and_problem(database_session: AsyncSession, instrument: Instrument) -> tuple[bool, LoadProblem | None]:
    await database_session.refresh(instrument)
    return instrument.is_ready, instrument.load_problem
