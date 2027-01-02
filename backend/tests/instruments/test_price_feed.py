"""`PriceFeed` with a real websocket to `fake_stream`, and a real Valkey."""

import json
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Final

import anyio
import anyio.lowlevel
import httpx2
import pytest
import redis.exceptions
from redis.asyncio import Redis
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.candles.types import MINUTE_LENGTH
from app.core import channel_listener as channel_listener_module
from app.core.channel_listener import ChannelListener, ChannelWatch
from app.core.config import LogFormat
from app.core.logging import configure_logging
from app.core.time import to_utc
from app.instruments.binance.client import create_binance_clients
from app.instruments.jobs import PriceFeed
from app.instruments.live_minutes import channel_name, read_message
from app.instruments.models import Instrument, LoadProblem, Market
from app.instruments.types import LiveMinute
from tests.instruments.fake_binance_stream import FakeBinanceStream
from tests.support.channels import hear
from tests.support.fake_binance import FakeBinance
from tests.support.instruments import add_usdt_instrument

pytestmark = pytest.mark.anyio

BTC_CHANNEL: Final = channel_name(Market.PERP, "BTCUSDT")
ETH_CHANNEL: Final = channel_name(Market.PERP, "ETHUSDT")
# The minute after the newest one that `fake_binance` serves.
NEXT_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))
A_MOMENT: Final = 0.05
# Long enough for a price that should not come.
SHORT_WAIT_SECONDS: Final = 0.3


@pytest.fixture(autouse=True)
def short_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.instruments.jobs.FEED_RETRY_WAITS_SECONDS", (A_MOMENT,))
    monkeypatch.setattr("app.instruments.jobs.QUIET_COIN_SECONDS", A_MOMENT)
    monkeypatch.setattr("app.instruments.jobs.SECONDS_BETWEEN_QUIET_COIN_CHECKS", A_MOMENT)
    monkeypatch.setattr("app.instruments.jobs.VALKEY_RETRY_SECONDS", A_MOMENT)


@pytest.fixture
async def bitcoin(database_session: AsyncSession) -> Instrument:
    return await add_usdt_instrument(database_session, "BTC", Market.PERP)


@pytest.fixture
def channel_watch(channel_listener: ChannelListener) -> Iterator[ChannelWatch]:
    """Hears both coins."""
    with channel_listener.watch() as watch:
        watch.set_channels(frozenset({BTC_CHANNEL, ETH_CHANNEL}))
        yield watch


@pytest.fixture
def price_feed(
    turn_taking_session_factory: async_sessionmaker[AsyncSession], binance_http_client: httpx2.AsyncClient, valkey_client: Redis
) -> PriceFeed:
    binance_client = create_binance_clients(binance_http_client)[Market.PERP]
    return PriceFeed(Market.PERP, turn_taking_session_factory, binance_client, valkey_client)


@pytest.fixture
async def running_feed(price_feed: PriceFeed, bitcoin: Instrument, fake_stream: FakeBinanceStream) -> AsyncIterator[PriceFeed]:
    """Follows BTC."""
    del bitcoin, fake_stream
    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        yield price_feed
        task_group.cancel_scope.cancel()


@pytest.mark.usefixtures("bitcoin")
async def test_nothing_goes_out_before_the_older_minutes_are_there(
    price_feed: PriceFeed, fake_binance: FakeBinance, fake_stream: FakeBinanceStream, channel_watch: ChannelWatch
) -> None:
    """A chart would show them as a hole. A trade during that request isn't lost."""
    answer_can_come = anyio.Event()
    fake_binance.before_answering = lambda _request: answer_can_come.wait()

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await _wait_until(lambda: len(fake_binance.candle_requests()) > 0)
        await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME)
        assert await _hears_nothing(channel_watch)
        answer_can_come.set()

        minutes = await _hear_minutes(channel_watch, BTC_CHANNEL)
        task_group.cancel_scope.cancel()

    assert len(minutes) == 15
    assert [minute.open_time for minute in minutes[-2:]] == [NEXT_OPEN_TIME - MINUTE_LENGTH, NEXT_OPEN_TIME]


@pytest.mark.usefixtures("bitcoin")
async def test_the_older_minutes_are_asked_for_only_once_the_coin_is_followed(
    price_feed: PriceFeed, fake_binance: FakeBinance, fake_stream: FakeBinanceStream
) -> None:
    """A trade between the two would be lost."""
    fake_stream.is_confirming = False

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await _wait_until(lambda: len(fake_stream.requests) == 1)
        await anyio.sleep(SHORT_WAIT_SECONDS)
        task_group.cancel_scope.cancel()

    assert fake_binance.candle_requests() == []


@pytest.mark.usefixtures("running_feed")
async def test_every_change_goes_out(fake_stream: FakeBinanceStream, channel_watch: ChannelWatch) -> None:
    await hear(channel_watch)

    for trade_count, close in [(1, "27001"), (2, "27002")]:
        await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME, trade_count=trade_count, close=close)
        await _hear_until(channel_watch, lambda minutes, close=close: str(minutes[-1].close) == close)


async def test_a_new_coin_can_have_only_a_few_minutes(
    fake_binance: FakeBinance, bitcoin: Instrument, price_feed: PriceFeed, fake_stream: FakeBinanceStream, channel_watch: ChannelWatch
) -> None:
    del bitcoin, fake_stream
    fake_binance.rows = fake_binance.rows[:3]

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        assert len(await _hear_minutes(channel_watch, BTC_CHANNEL)) == 3
        task_group.cancel_scope.cancel()


@pytest.mark.usefixtures("running_feed")
async def test_a_quiet_coin_still_goes_out(channel_watch: ChannelWatch) -> None:
    first_minutes = await _hear_minutes(channel_watch, BTC_CHANNEL)

    assert await _hear_minutes(channel_watch, BTC_CHANNEL) == first_minutes


@pytest.mark.usefixtures("running_feed")
async def test_a_coin_binance_says_nothing_about_stops_until_it_does(
    fake_stream: FakeBinanceStream, channel_watch: ChannelWatch, monkeypatch: pytest.MonkeyPatch
) -> None:
    await hear(channel_watch)
    monkeypatch.setattr("app.instruments.jobs.MAX_COIN_SILENCE_SECONDS", A_MOMENT)
    await anyio.sleep(3 * A_MOMENT)
    await channel_watch.next_messages(max_wait_seconds=0)

    assert await _hears_nothing(channel_watch)
    await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME)
    assert (await _hear_minutes(channel_watch, BTC_CHANNEL))[-1].open_time == NEXT_OPEN_TIME


@pytest.mark.usefixtures("running_feed")
async def test_a_connection_without_any_price_is_replaced(
    fake_stream: FakeBinanceStream, channel_watch: ChannelWatch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It still answers pings."""
    await hear(channel_watch)
    monkeypatch.setattr("app.instruments.jobs.MAX_FEED_SILENCE_SECONDS", 2 * A_MOMENT)

    await _wait_until(lambda: fake_stream.connection_count == 2)


async def test_a_silent_coin_stays_silent_after_connecting_again(
    database_session: AsyncSession,
    price_feed: PriceFeed,
    fake_stream: FakeBinanceStream,
    channel_watch: ChannelWatch,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each connection still gets the recent minutes, which would look like live prices."""
    for base_asset in ("BTC", "ETH"):
        await add_usdt_instrument(database_session, base_asset, Market.PERP)

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await hear(channel_watch)
        monkeypatch.setattr("app.instruments.jobs.MAX_COIN_SILENCE_SECONDS", 3 * A_MOMENT)
        monkeypatch.setattr("app.instruments.jobs.MAX_FEED_SILENCE_SECONDS", 2 * A_MOMENT)
        await _wait_until(lambda: fake_stream.connection_count == 3)
        await channel_watch.next_messages(max_wait_seconds=0)
        assert await _hears_nothing(channel_watch)

        # The last connection stays, so the price can't get lost.
        monkeypatch.setattr("app.instruments.jobs.MAX_FEED_SILENCE_SECONDS", 90)
        await anyio.sleep(SHORT_WAIT_SECONDS)
        await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME)
        for _ in range(2):
            assert list(await hear(channel_watch)) == [BTC_CHANNEL]
        task_group.cancel_scope.cancel()


async def test_a_coin_without_any_minute_goes_out_once_it_has_one(
    fake_binance: FakeBinance, bitcoin: Instrument, price_feed: PriceFeed, fake_stream: FakeBinanceStream, channel_watch: ChannelWatch
) -> None:
    del bitcoin, fake_stream
    later_rows = fake_binance.rows[:1]
    fake_binance.rows = []

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await _wait_until(lambda: len(fake_binance.candle_requests()) > 1)
        assert await _hears_nothing(channel_watch)

        fake_binance.rows = later_rows
        assert len(await _hear_minutes(channel_watch, BTC_CHANNEL)) == 1
        task_group.cancel_scope.cancel()


async def test_one_coin_whose_request_fails_does_not_stop_the_others(
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    channel_watch: ChannelWatch,
    price_feed: PriceFeed,
    fake_stream: FakeBinanceStream,
) -> None:
    for base_asset in ("BTC", "ETH"):
        await add_usdt_instrument(database_session, base_asset, Market.PERP)
    is_failing = True

    def fail_for_ether(request: httpx2.Request) -> None:
        if is_failing and request.url.params["symbol"] == "ETHUSDT":
            error = httpx2.ConnectError("refused")
            raise error

    fake_binance.before_answering = fail_for_ether

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        for _ in range(3):
            assert list(await hear(channel_watch)) == [BTC_CHANNEL]
        is_failing = False
        await _hear_minutes(channel_watch, ETH_CHANNEL)
        task_group.cancel_scope.cancel()

    assert fake_stream.connection_count == 1


async def test_old_prices_stop_with_the_connection_and_new_ones_start_over(
    running_feed: PriceFeed,
    fake_stream: FakeBinanceStream,
    channel_watch: ChannelWatch,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del running_feed
    configure_logging(LogFormat.JSON, "INFO")
    await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME)
    await _hear_until(channel_watch, lambda minutes: minutes[-1].open_time == NEXT_OPEN_TIME)
    monkeypatch.setattr("app.instruments.jobs.FEED_RETRY_WAITS_SECONDS", (2 * SHORT_WAIT_SECONDS,))
    # Tries twice, so the log shows whether both failures are in it.
    fake_stream.refusals = [(HTTPStatus.SERVICE_UNAVAILABLE, {})]

    await fake_stream.cut_connection()
    await anyio.sleep(A_MOMENT)
    await channel_watch.next_messages(max_wait_seconds=0)

    assert await _hears_nothing(channel_watch)
    minutes = await _hear_minutes(channel_watch, BTC_CHANNEL)
    assert minutes[-1].open_time == NEXT_OPEN_TIME - MINUTE_LENGTH
    # It logs after sending, so wait for one more.
    await hear(channel_watch)
    events = [json.loads(log_line)["event"] for log_line in capsys.readouterr().err.splitlines()]
    assert [event for event in events if event.startswith("price_feed")] == ["price_feed_lost", "price_feed_works_again"]


@pytest.mark.usefixtures("short_coin_reads", "running_feed")
async def test_an_added_coin_is_followed_and_a_removed_one_is_not(
    bitcoin: Instrument,
    fake_stream: FakeBinanceStream,
    turn_taking_session_factory: async_sessionmaker[AsyncSession],
    channel_watch: ChannelWatch,
) -> None:
    await _hear_minutes(channel_watch, BTC_CHANNEL)

    async with turn_taking_session_factory() as database_session:
        await add_usdt_instrument(database_session, "ETH", Market.PERP, is_ready=False)
    await _hear_minutes(channel_watch, ETH_CHANNEL)

    async with turn_taking_session_factory() as database_session:
        removed_instrument = await database_session.get_one(Instrument, bitcoin.id)
        removed_instrument.is_active = False
        await database_session.commit()
    await _wait_until(lambda: fake_stream.requests[-1]["method"] == "UNSUBSCRIBE")
    await channel_watch.next_messages(max_wait_seconds=0)

    assert list(await hear(channel_watch)) == [ETH_CHANNEL]
    assert fake_stream.requests[-1]["params"] == ["btcusdt@kline_1m"]
    assert fake_stream.connection_count == 1


async def test_a_coin_that_is_not_trading_is_not_followed(
    database_session: AsyncSession, price_feed: PriceFeed, fake_stream: FakeBinanceStream, channel_watch: ChannelWatch, bitcoin: Instrument
) -> None:
    del bitcoin
    stopped_instrument = await add_usdt_instrument(database_session, "ETH", Market.PERP)
    stopped_instrument.load_problem = LoadProblem.NOT_TRADING
    await database_session.commit()

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await hear(channel_watch)
        task_group.cancel_scope.cancel()

    assert [request["params"] for request in fake_stream.requests] == [["btcusdt@kline_1m"]]


@pytest.mark.usefixtures("short_coin_reads", "running_feed")
async def test_without_postgres_it_goes_on_with_the_coins_it_knows(
    fake_stream: FakeBinanceStream, channel_watch: ChannelWatch, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also after it had to connect again."""
    await hear(channel_watch)

    async def fail(_database_session: AsyncSession) -> list[Instrument]:
        statement, reason = "SELECT", "connection refused"
        raise OperationalError(statement, None, Exception(reason))

    monkeypatch.setattr("app.instruments.crud.select_active_instruments", fail)
    await fake_stream.cut_connection()
    await _wait_until(lambda: len(fake_stream.requests) == 2)
    await channel_watch.next_messages(max_wait_seconds=0)

    await _hear_minutes(channel_watch, BTC_CHANNEL)


async def test_without_valkey_it_keeps_its_connection_and_minutes(
    running_feed: PriceFeed,
    fake_stream: FakeBinanceStream,
    channel_watch: ChannelWatch,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del running_feed
    configure_logging(LogFormat.JSON, "INFO")
    await hear(channel_watch)
    failures = iter([redis.exceptions.ConnectionError()] * 3)
    publish = channel_listener_module.publish

    async def fail_three_times(valkey_client: Redis, channel: str, text: str) -> None:
        failure = next(failures, None)
        if failure is not None:
            raise failure
        await publish(valkey_client, channel, text)

    monkeypatch.setattr("app.instruments.jobs.publish", fail_three_times)
    await fake_stream.send_minute("BTCUSDT", NEXT_OPEN_TIME)

    await _hear_until(channel_watch, lambda minutes: minutes[-1].open_time == NEXT_OPEN_TIME)
    # It logs after sending, so wait for one more.
    await hear(channel_watch)
    assert fake_stream.connection_count == 1
    log_entries = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    assert [log_entry["event"] for log_entry in log_entries] == ["prices_not_sent", "prices_sent_again"]
    assert "lost_seconds" in log_entries[-1]


async def test_it_waits_longer_after_every_failure_and_starts_over_once_it_works(
    price_feed: PriceFeed, bitcoin: Instrument, fake_stream: FakeBinanceStream, channel_watch: ChannelWatch, monkeypatch: pytest.MonkeyPatch
) -> None:
    del bitcoin
    waits: list[float] = []
    coin_read_seconds = 1000

    async def note_wait(seconds: float) -> None:
        if seconds == coin_read_seconds:
            await anyio.sleep_forever()
        waits.append(seconds)
        await anyio.lowlevel.checkpoint()

    monkeypatch.setattr("app.instruments.jobs.sleep", note_wait)
    monkeypatch.setattr("app.instruments.jobs.SECONDS_BETWEEN_COIN_READS", coin_read_seconds)
    monkeypatch.setattr("app.instruments.jobs.FEED_RETRY_WAITS_SECONDS", (1, 2, 4, 8, 16, 30))
    fake_stream.refusals = [(HTTPStatus.SERVICE_UNAVAILABLE, {})] * 7 + [(HTTPStatus.TOO_MANY_REQUESTS, {"Retry-After": "75"})]

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(price_feed.run)
        await hear(channel_watch)
        await fake_stream.cut_connection()
        await _wait_until(lambda: fake_stream.connection_count == 2)
        task_group.cancel_scope.cancel()

    assert waits == [1, 2, 4, 8, 16, 30, 30, 75, 1]


@pytest.fixture
def short_coin_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.instruments.jobs.SECONDS_BETWEEN_COIN_READS", A_MOMENT)


async def _hear_minutes(channel_watch: ChannelWatch, channel: str) -> list[LiveMinute]:
    with anyio.fail_after(5):
        while True:
            messages = await hear(channel_watch)
            if channel in messages:
                return read_message(messages[channel])


async def _hear_until(channel_watch: ChannelWatch, is_expected: Callable[[list[LiveMinute]], bool]) -> None:
    with anyio.fail_after(5):
        while not is_expected(await _hear_minutes(channel_watch, BTC_CHANNEL)):
            pass


async def _hears_nothing(channel_watch: ChannelWatch) -> bool:
    return await channel_watch.next_messages(max_wait_seconds=SHORT_WAIT_SECONDS) == {}


async def _wait_until(is_true: Callable[[], bool]) -> None:
    for _ in range(500):
        if is_true():
            return
        await anyio.sleep(0.01)
    pytest.fail("It never happened")
