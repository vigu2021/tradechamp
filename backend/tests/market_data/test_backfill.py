"""Loading history from a stand-in for Binance, 10 candles a page. The recorded candles go from 12:20 to 14:19, with a gap."""

from datetime import UTC, datetime, timedelta
from typing import Final

import httpx2
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.core.errors.codes import AppError
from app.core.time import UtcDateTime, to_utc
from app.market_data.backfill import backfill_candles
from app.market_data.binance import BinanceClient
from app.market_data.errors import MarketDataError
from app.market_data.models import Candle, Instrument, Market
from app.market_data.schemas import ImpossibleCandleError, SavedRange
from app.market_data.service import backfill_last_five_years
from tests.support.fake_binance import FakeBinance, milliseconds

pytestmark = pytest.mark.anyio

FIRST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 12, 20, tzinfo=UTC))
NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
ONE_DAY: Final = timedelta(days=1)


@pytest.fixture(autouse=True)
def small_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.market_data.binance.MAX_CANDLES_PER_PAGE", 10)


class Backfill:
    """Runs the load as often as a test needs, on the test's database and stand-in."""

    def __init__(self, database_session_factory: async_sessionmaker[AsyncSession], binance_client: BinanceClient) -> None:
        self._database_session_factory = database_session_factory
        self._binance_client = binance_client

    async def run(
        self,
        *,
        symbol: str = "BTCUSDT",
        market: Market = Market.SPOT,
        history_length: timedelta = ONE_DAY,
        stop_after_pages: int | None = None,
    ) -> list[SavedRange]:
        saved_ranges = backfill_candles(
            self._database_session_factory, self._binance_client, symbol=symbol, market=market, history_length=history_length
        )
        seen_ranges = []
        async for saved_range in saved_ranges:
            seen_ranges.append(saved_range)
            if len(seen_ranges) == stop_after_pages:
                break
        return seen_ranges


@pytest.fixture
def backfill(database_session_factory: async_sessionmaker[AsyncSession], binance_client: BinanceClient) -> Backfill:
    return Backfill(database_session_factory, binance_client)


async def test_a_first_load_saves_everything_newest_page_first(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    """Also crosses Binance's own gap, which must not look like the end of the history."""
    saved_ranges = await backfill.run()

    assert [saved_range.newest_open_time for saved_range in saved_ranges] == [NEWEST_OPEN_TIME] * 4
    assert [f"{saved_range.oldest_open_time:%H:%M}" for saved_range in saved_ranges] == ["14:10", "14:00", "12:30", "12:20"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_stopped_load_catches_up_and_then_continues(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 6, tzinfo=UTC))
    await backfill.run(stop_after_pages=1)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[17:25]

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    saved_ranges = await backfill.run()

    assert [f"{saved_range.newest_open_time:%H:%M}" for saved_range in saved_ranges[:3]] == ["14:04", "14:14", "14:19"]
    assert [f"{saved_range.oldest_open_time:%H:%M}" for saved_range in saved_ranges[3:]] == ["12:27", "12:20"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_stopping_halfway_through_catching_up_leaves_no_hole(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 12, 33, tzinfo=UTC))
    await backfill.run()

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    await backfill.run(stop_after_pages=2)
    saved_open_times = await _saved_open_times(database_session)
    assert len(saved_open_times) < len(fake_binance.rows)
    assert saved_open_times == _open_times(fake_binance)[: len(saved_open_times)]

    await backfill.run()

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_finished_load_only_catches_up(database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await backfill.run(history_length=timedelta(hours=1))
    saved_before = await _saved_open_times(database_session)
    fake_binance.requests.clear()

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    await backfill.run(history_length=timedelta(hours=1))

    assert await _saved_open_times(database_session) == [*saved_before, *_open_times(fake_binance)[-5:]]
    assert all("startTime" in request.url.params for request in fake_binance.candle_requests())


async def test_the_load_ends_once_the_history_is_long_enough(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    await backfill.run(history_length=timedelta(minutes=15))

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-20:]


async def test_the_load_ends_when_the_coins_first_candle_is_already_saved(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    await backfill.run()
    fake_binance.requests.clear()

    await backfill.run()

    requests_going_back = [request for request in fake_binance.candle_requests() if "endTime" in request.url.params]
    assert len(requests_going_back) == 1
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_minutes_that_passed_during_a_long_load_are_saved_too(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))

    def let_time_pass_while_going_back(request: httpx2.Request) -> None:
        if "endTime" in request.url.params:
            fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))

    fake_binance.before_answering = let_time_pass_while_going_back

    await backfill.run()

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_coin_without_a_finished_candle_saves_none(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    fake_binance.now = FIRST_OPEN_TIME

    assert await backfill.run() == []
    assert await _saved_open_times(database_session) == []


@pytest.mark.parametrize(
    ("symbol", "market"),
    [("NOPEUSDT", Market.SPOT), ("BTCUSDT_270326", Market.PERP), ("BTTUSDT", Market.SPOT)],
    ids=["unknown", "dated future", "not trading"],
)
async def test_a_refused_symbol_saves_nothing_not_even_the_instrument(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill, symbol: str, market: Market
) -> None:
    with pytest.raises(AppError):
        await backfill.run(symbol=symbol, market=market)

    assert await database_session.scalar(select(func.count()).select_from(Instrument)) == 0
    assert fake_binance.candle_requests() == []


async def test_a_coin_that_stopped_trading_keeps_its_candles_and_gets_no_new_ones(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await backfill.run()
    saved_before = await _saved_open_times(database_session)

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [{"symbol": "BTCUSDT", "status": "BREAK"}]})]
    with pytest.raises(AppError) as raised:
        await backfill.run()

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_TRADING
    assert await _saved_open_times(database_session) == saved_before


async def test_an_impossible_candle_stops_the_load_and_is_named(
    database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    """Its page is not saved, so the hole is at the end, and the next run finds it."""
    impossible_row = fake_binance.rows[25]
    impossible_row[2] = "1.00000000"

    with pytest.raises(ImpossibleCandleError) as raised:
        await backfill.run()

    assert milliseconds(raised.value.open_time) == impossible_row[0]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-10:]


async def test_no_transaction_is_open_during_a_request(
    database_connection: AsyncConnection, fake_binance: FakeBinance, backfill: Backfill
) -> None:
    """A session of the test's factory opens a savepoint, so an open one shows as a nested transaction."""
    was_open_during_request = []

    def look_for_a_transaction(_request: httpx2.Request) -> None:
        was_open_during_request.append(database_connection.in_nested_transaction())

    fake_binance.before_answering = look_for_a_transaction

    await backfill.run()

    assert was_open_during_request
    assert not any(was_open_during_request)


async def test_each_instrument_is_loaded_on_its_own(database_session: AsyncSession, fake_binance: FakeBinance, backfill: Backfill) -> None:
    await backfill.run(market=Market.SPOT)

    await backfill.run(market=Market.PERP)

    candle_counts = await database_session.scalars(select(func.count(Candle.open_time)).group_by(Candle.instrument_id))
    assert list(candle_counts) == [len(fake_binance.rows)] * 2


async def test_the_service_loads_five_years(
    monkeypatch: pytest.MonkeyPatch,
    database_session: AsyncSession,
    database_session_factory: async_sessionmaker[AsyncSession],
    fake_binance: FakeBinance,
) -> None:
    """One candle a page: it goes on at 4.9 years, and stops at the first candle past 5."""
    monkeypatch.setattr("app.market_data.binance.MAX_CANDLES_PER_PAGE", 1)
    monkeypatch.setattr("app.market_data.binance.SECONDS_BETWEEN_REQUESTS", 0)
    newest_row = fake_binance.rows[-1]
    open_times = [milliseconds(NEWEST_OPEN_TIME - timedelta(days=365 * years)) for years in (5.2, 5.1, 4.9, 0)]
    fake_binance.rows = [[open_time, *newest_row[1:]] for open_time in open_times]

    async with fake_binance.open_http_client() as http_client:
        async for _ in backfill_last_five_years(database_session_factory, http_client, symbol="BTCUSDT", market=Market.SPOT):
            pass

    assert await _saved_open_times(database_session) == open_times[1:]


async def test_the_service_takes_a_symbol_as_typed(
    database_session: AsyncSession, database_session_factory: async_sessionmaker[AsyncSession], fake_binance: FakeBinance
) -> None:
    async with fake_binance.open_http_client() as http_client:
        saved_ranges = backfill_last_five_years(database_session_factory, http_client, symbol=" btcusdt ", market=Market.SPOT)
        await anext(saved_ranges)

    assert (await database_session.scalars(select(Instrument.symbol))).all() == ["BTCUSDT"]


def _open_times(fake_binance: FakeBinance) -> list[int]:
    return [int(row[0]) for row in fake_binance.rows]


async def _saved_open_times(database_session: AsyncSession) -> list[int]:
    """In Binance's milliseconds, oldest first."""
    open_times: list[UtcDateTime] = list(await database_session.scalars(select(Candle.open_time).order_by(Candle.open_time)))
    return [milliseconds(open_time) for open_time in open_times]
