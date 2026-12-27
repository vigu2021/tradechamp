from contextlib import suppress
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

import httpx2
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.core.errors.codes import AppError
from app.core.time import UtcDateTime, to_utc
from app.market_data.errors import MarketDataError
from app.market_data.models import Candle, Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, MinuteCandle, SavedRange, Timeframe, TimeframeCandle
from app.market_data.service import backfill_last_five_years, find_or_create_instrument, read_candles, save_candles
from tests.market_data.fake_clock import FakeClock
from tests.support.fake_binance import FakeBinance, milliseconds

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))
# The recorded candles that `fake_binance` serves.
FIRST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 12, 20, tzinfo=UTC))
NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))


class LoadStoppedError(Exception):
    """Raised by a test's `show_progress`, to stop a load halfway."""


@pytest.fixture
def fake_binance(fake_binance: FakeBinance, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch) -> FakeBinance:
    """10 candles a page, without really waiting between requests."""
    assert fake_clock.sleeps == []
    monkeypatch.setattr("app.market_data.binance.MAX_CANDLES_PER_PAGE", 10)
    return fake_binance


@pytest.mark.parametrize("market", list(Market))
async def test_a_new_instrument_is_active_with_a_trimmed_uppercase_symbol(database_session: AsyncSession, market: Market) -> None:
    """Also fails if a market is added to `Market` without a migration updating the database's CHECK."""
    instrument = await find_or_create_instrument(database_session, symbol=" btcusdt ", market=market)

    assert instrument.symbol == "BTCUSDT"
    assert instrument.market is market
    assert instrument.is_active is True


async def test_a_symbol_can_have_letters_outside_a_to_z(database_session: AsyncSession) -> None:
    """Binance trades some."""
    instrument = await find_or_create_instrument(database_session, symbol="币安人生USDT", market=Market.SPOT)

    assert instrument.symbol == "币安人生USDT"


async def test_an_existing_instrument_is_found_again(database_session: AsyncSession, instrument: Instrument) -> None:
    await find_or_create_instrument(database_session, symbol="BTCUSDT", market=Market.PERP)

    found_instrument = await find_or_create_instrument(database_session, symbol="btcusdt", market=Market.SPOT)

    assert found_instrument.id == instrument.id


async def test_spot_and_perp_are_different_instruments(database_session: AsyncSession, instrument: Instrument) -> None:
    perp = await find_or_create_instrument(database_session, symbol="BTCUSDT", market=Market.PERP)

    assert perp.id != instrument.id


async def test_a_saved_candle_keeps_its_exact_values(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(
        database_session,
        instrument.id,
        [
            MinuteCandle(
                open_time=MIDNIGHT,
                open=Decimal("0.000000012345678901"),
                high=Decimal("123456789.12345678"),
                low=Decimal("0.00000001"),
                close=Decimal("0.3"),
                volume=Decimal("98765432109876.12345678"),
            )
        ],
    )

    assert await _read(database_session, instrument, until=MIDNIGHT + MINUTE_LENGTH) == [
        TimeframeCandle(
            open_time=MIDNIGHT,
            open=Decimal("0.000000012345678901"),
            high=Decimal("123456789.12345678"),
            low=Decimal("0.00000001"),
            close=Decimal("0.3"),
            volume=Decimal("98765432109876.12345678"),
            is_complete=True,
        )
    ]


async def test_saving_a_candle_again_leaves_the_first_one(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT, price=100)])

    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT, price=200), _minute(MIDNIGHT + MINUTE_LENGTH, price=300)])

    candles = await _read(database_session, instrument, until=MIDNIGHT + 2 * MINUTE_LENGTH)
    assert [candle.open for candle in candles] == [100, 300]


async def test_saving_no_candles_does_nothing(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [])

    assert await _read(database_session, instrument, until=MIDNIGHT) == []


async def test_saving_leaves_the_commit_to_the_caller(database_session: AsyncSession, instrument: Instrument) -> None:
    instrument_id = instrument.id
    await database_session.commit()
    await save_candles(database_session, instrument_id, [_minute(MIDNIGHT)])

    await database_session.rollback()

    assert (
        await read_candles(database_session, instrument_id, timeframe=Timeframe.ONE_MINUTE, until=MIDNIGHT + MINUTE_LENGTH, max_count=10)
        == []
    )


async def test_a_larger_candle_combines_its_minutes(database_session: AsyncSession, instrument: Instrument) -> None:
    """Saved out of order, so the open and close can only be right if they follow the time."""
    minutes = [
        _minute(MIDNIGHT + 4 * MINUTE_LENGTH, price=103, close=104, volume=5),
        _minute(MIDNIGHT + 1 * MINUTE_LENGTH, price=150, volume=2),
        _minute(MIDNIGHT, price=100, close=101, volume=1),
        _minute(MIDNIGHT + 3 * MINUTE_LENGTH, price=50, volume=4),
        _minute(MIDNIGHT + 2 * MINUTE_LENGTH, price=102, volume=3),
    ]
    await save_candles(database_session, instrument.id, minutes)

    candles = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=MIDNIGHT + timedelta(minutes=5))

    assert candles == [
        TimeframeCandle(
            open_time=MIDNIGHT,
            open=Decimal(100),
            high=Decimal(151),
            low=Decimal(49),
            close=Decimal(104),
            volume=Decimal(15),
            is_complete=True,
        )
    ]


@pytest.mark.parametrize(
    ("timeframe", "minute_count"),
    [
        (Timeframe.ONE_MINUTE, 1),
        (Timeframe.FIVE_MINUTES, 5),
        (Timeframe.FIFTEEN_MINUTES, 15),
        (Timeframe.ONE_HOUR, 60),
        (Timeframe.FOUR_HOURS, 240),
        (Timeframe.ONE_DAY, 1440),
    ],
)
async def test_each_timeframe_splits_exactly_at_its_edge(
    database_session: AsyncSession, instrument: Instrument, timeframe: Timeframe, minute_count: int
) -> None:
    """The last minute before midnight UTC belongs to the candle before it, and midnight to the next."""
    length = timedelta(minutes=minute_count)
    first_open_time = MIDNIGHT - length
    await save_candles(database_session, instrument.id, [_minute(first_open_time + n * MINUTE_LENGTH) for n in range(2 * minute_count)])

    candles = await _read(database_session, instrument, timeframe, until=MIDNIGHT + length)

    assert [(candle.open_time, candle.is_complete) for candle in candles] == [(first_open_time, True), (MIDNIGHT, True)]
    assert [candle.volume for candle in candles] == [minute_count] * 2


async def test_a_candle_with_a_missing_minute_is_incomplete(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT + n * MINUTE_LENGTH) for n in (0, 1, 3, 4)])

    [candle] = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=MIDNIGHT + timedelta(minutes=5))

    assert candle.is_complete is False


async def test_a_stretch_without_minutes_is_left_out(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT), _minute(MIDNIGHT + 3 * MINUTE_LENGTH)])

    candles = await _read(database_session, instrument, until=MIDNIGHT + 4 * MINUTE_LENGTH)

    assert [candle.open_time for candle in candles] == [MIDNIGHT, MIDNIGHT + 3 * MINUTE_LENGTH]


async def test_only_minutes_finished_by_then_are_read(database_session: AsyncSession, instrument: Instrument) -> None:
    """At 00:02:59 the minute that opened at 00:02 isn't over, so a backtest standing there must not see it."""
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT + n * MINUTE_LENGTH, price=100 + n) for n in range(5)])

    [candle] = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=MIDNIGHT + timedelta(minutes=2, seconds=59))

    assert candle.close == 101
    assert candle.is_complete is False


@pytest.mark.parametrize(
    ("until", "newest_volume"),
    [(MIDNIGHT + timedelta(minutes=20), 5), (MIDNIGHT + timedelta(minutes=18, seconds=30), 3)],
    ids=["at an edge", "inside a candle"],
)
async def test_the_newest_candles_are_read_oldest_first(
    database_session: AsyncSession, instrument: Instrument, until: UtcDateTime, newest_volume: int
) -> None:
    """The oldest one must have all its minutes, wherever `until` falls."""
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT + n * MINUTE_LENGTH) for n in range(20)])

    candles = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=until, max_count=2)

    assert [(candle.open_time, candle.volume) for candle in candles] == [
        (MIDNIGHT + timedelta(minutes=10), 5),
        (MIDNIGHT + timedelta(minutes=15), newest_volume),
    ]


async def test_one_instrument_never_shows_anothers_candles(database_session: AsyncSession, instrument: Instrument) -> None:
    perp = await find_or_create_instrument(database_session, symbol="BTCUSDT", market=Market.PERP)
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT, price=100)])
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT + MINUTE_LENGTH, price=100)])
    await save_candles(database_session, perp.id, [_minute(MIDNIGHT, price=200)])

    candles = await _read(database_session, perp, until=MIDNIGHT + 2 * MINUTE_LENGTH)

    assert [(candle.open_time, candle.open, candle.volume) for candle in candles] == [(MIDNIGHT, 200, 1)]


@pytest.mark.parametrize("max_count", [0, 1001])
async def test_reading_too_few_or_too_many_candles_is_refused(
    database_session: AsyncSession, instrument: Instrument, max_count: int
) -> None:
    with pytest.raises(ValueError, match="max_count"):
        await _read(database_session, instrument, until=MIDNIGHT, max_count=max_count)


@pytest.mark.parametrize("max_count", [1, 1000])
async def test_the_smallest_and_largest_count_are_accepted(database_session: AsyncSession, instrument: Instrument, max_count: int) -> None:
    await save_candles(database_session, instrument.id, [_minute(MIDNIGHT)])

    assert len(await _read(database_session, instrument, until=MIDNIGHT + MINUTE_LENGTH, max_count=max_count)) == 1


async def test_reading_across_a_clock_change_misses_nothing(database_session: AsyncSession, instrument: Instrument) -> None:
    """New York's clocks jump from 02:00 to 03:00 on this day, so 03:30 there is 07:30 UTC."""
    first_open_time = to_utc(datetime(2026, 3, 8, 6, 30, tzinfo=UTC))
    await save_candles(database_session, instrument.id, [_minute(first_open_time + n * MINUTE_LENGTH) for n in range(60)])

    until = to_utc(datetime(2026, 3, 8, 3, 30, tzinfo=ZoneInfo("America/New_York")))
    candles = await _read(database_session, instrument, until=until, max_count=60)

    assert len(candles) == 60
    assert candles[0].open_time == first_open_time


async def test_a_first_load_saves_everything_newest_page_first(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """Also crosses Binance's own gap, which must not look like the end of the history."""
    saved_ranges = await _backfill(database_session_factory, fake_binance)

    assert [saved_range.newest_open_time for saved_range in saved_ranges] == [NEWEST_OPEN_TIME] * 4
    assert [f"{saved_range.oldest_open_time:%H:%M}" for saved_range in saved_ranges] == ["14:10", "14:00", "12:30", "12:20"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_stopped_load_catches_up_and_then_continues(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 6, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance, stop_after_pages=1)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[17:25]

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    saved_ranges = await _backfill(database_session_factory, fake_binance)

    assert [f"{saved_range.newest_open_time:%H:%M}" for saved_range in saved_ranges[:3]] == ["14:04", "14:14", "14:19"]
    assert [f"{saved_range.oldest_open_time:%H:%M}" for saved_range in saved_ranges[3:]] == ["12:27", "12:20"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_stopping_halfway_through_catching_up_leaves_no_hole(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 12, 33, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance, stop_after_pages=2)
    saved_open_times = await _saved_open_times(database_session)
    assert len(saved_open_times) < len(fake_binance.rows)
    assert saved_open_times == _open_times(fake_binance)[: len(saved_open_times)]

    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_finished_load_only_catches_up(
    monkeypatch: pytest.MonkeyPatch,
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    database_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    monkeypatch.setattr("app.market_data.service.FIVE_YEARS", timedelta(hours=1))
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)
    saved_before = await _saved_open_times(database_session)
    fake_binance.requests.clear()

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == [*saved_before, *_open_times(fake_binance)[-5:]]
    assert all("startTime" in request.url.params for request in fake_binance.candle_requests())


async def test_the_load_ends_once_the_history_is_long_enough(
    monkeypatch: pytest.MonkeyPatch,
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    database_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    monkeypatch.setattr("app.market_data.service.FIVE_YEARS", timedelta(minutes=15))
    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-20:]


async def test_the_load_ends_when_the_coins_first_candle_is_already_saved(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance)
    fake_binance.requests.clear()

    await _backfill(database_session_factory, fake_binance)

    requests_going_back = [request for request in fake_binance.candle_requests() if "endTime" in request.url.params]
    assert len(requests_going_back) == 1
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_minutes_that_passed_during_a_long_load_are_saved_too(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))

    def let_time_pass_while_going_back(request: httpx2.Request) -> None:
        if "endTime" in request.url.params:
            fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))

    fake_binance.before_answering = let_time_pass_while_going_back

    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_coin_without_a_finished_candle_saves_none(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = FIRST_OPEN_TIME

    assert await _backfill(database_session_factory, fake_binance) == []
    assert await _saved_open_times(database_session) == []


@pytest.mark.parametrize(
    ("symbol", "market"),
    [("NOPEUSDT", Market.SPOT), ("BTCUSDT_270326", Market.PERP), ("BTTUSDT", Market.SPOT)],
    ids=["unknown", "dated future", "not trading"],
)
async def test_a_refused_symbol_saves_nothing_not_even_the_instrument(
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    database_session_factory: async_sessionmaker[AsyncSession],
    symbol: str,
    market: Market,
) -> None:
    with pytest.raises(AppError):
        await _backfill(database_session_factory, fake_binance, symbol=symbol, market=market)

    assert await database_session.scalar(select(func.count()).select_from(Instrument)) == 0
    assert fake_binance.candle_requests() == []


async def test_a_coin_that_stopped_trading_keeps_its_candles_and_gets_no_new_ones(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)
    saved_before = await _saved_open_times(database_session)

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [{"symbol": "BTCUSDT", "status": "BREAK"}]})]
    with pytest.raises(AppError) as raised:
        await _backfill(database_session_factory, fake_binance)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_TRADING
    assert await _saved_open_times(database_session) == saved_before


async def test_an_impossible_candle_stops_the_load_and_none_of_its_page_is_saved(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """So the hole is at the end, and the next run finds it."""
    fake_binance.rows[25][2] = "1.00000000"

    with pytest.raises(IntegrityError):
        await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-10:]


async def test_no_transaction_is_open_during_a_request(
    database_connection: AsyncConnection, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """A session of the test's factory opens a savepoint, so an open one shows as a nested transaction."""
    was_open_during_request = []

    def look_for_a_transaction(_request: httpx2.Request) -> None:
        was_open_during_request.append(database_connection.in_nested_transaction())

    fake_binance.before_answering = look_for_a_transaction

    await _backfill(database_session_factory, fake_binance)

    assert was_open_during_request
    assert not any(was_open_during_request)


async def test_each_instrument_is_loaded_on_its_own(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance, market=Market.SPOT)

    await _backfill(database_session_factory, fake_binance, market=Market.PERP)

    candle_counts = await database_session.scalars(select(func.count(Candle.open_time)).group_by(Candle.instrument_id))
    assert list(candle_counts) == [len(fake_binance.rows)] * 2


async def test_it_loads_five_years_and_returns_what_is_saved(
    monkeypatch: pytest.MonkeyPatch,
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    database_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """One candle a page: it goes on at 4.9 years, and stops at the first candle past 5."""
    monkeypatch.setattr("app.market_data.binance.MAX_CANDLES_PER_PAGE", 1)
    newest_row = fake_binance.rows[-1]
    open_times = [NEWEST_OPEN_TIME - timedelta(days=365 * years) for years in (5.2, 5.1, 4.9, 0)]
    fake_binance.rows = [[milliseconds(open_time), *newest_row[1:]] for open_time in open_times]

    async with fake_binance.open_http_client() as http_client:
        saved_range = await backfill_last_five_years(
            database_session_factory, http_client, symbol="BTCUSDT", market=Market.SPOT, show_progress=lambda _saved_range: None
        )

    assert saved_range == SavedRange(oldest_open_time=open_times[1], newest_open_time=NEWEST_OPEN_TIME)
    assert await _saved_open_times(database_session) == [milliseconds(open_time) for open_time in open_times[1:]]


async def test_a_load_takes_a_symbol_as_typed(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance, symbol=" btcusdt ")

    assert (await database_session.scalars(select(Instrument.symbol))).all() == ["BTCUSDT"]


async def _read(
    database_session: AsyncSession,
    instrument: Instrument,
    timeframe: Timeframe = Timeframe.ONE_MINUTE,
    *,
    until: UtcDateTime,
    max_count: int = 10,
) -> list[TimeframeCandle]:
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)


def _minute(open_time: UtcDateTime, *, price: int = 100, close: int | None = None, volume: int = 1) -> MinuteCandle:
    """A minute that opens at `price`, moves 1 up and down, and closes at `close`, or where it opened."""
    return MinuteCandle(
        open_time=open_time,
        open=Decimal(price),
        high=Decimal(price + 1),
        low=Decimal(price - 1),
        close=Decimal(price if close is None else close),
        volume=Decimal(volume),
    )


async def _backfill(
    database_session_factory: async_sessionmaker[AsyncSession],
    fake_binance: FakeBinance,
    *,
    symbol: str = "BTCUSDT",
    market: Market = Market.SPOT,
    stop_after_pages: int | None = None,
) -> list[SavedRange]:
    """Returns the saved range after each page. Stops as Ctrl+C would: right after a page, by an exception."""
    saved_ranges: list[SavedRange] = []

    def record_progress(saved_range: SavedRange) -> None:
        saved_ranges.append(saved_range)
        if len(saved_ranges) == stop_after_pages:
            raise LoadStoppedError

    async with fake_binance.open_http_client() as http_client:
        with suppress(LoadStoppedError):
            await backfill_last_five_years(
                database_session_factory, http_client, symbol=symbol, market=market, show_progress=record_progress
            )
    return saved_ranges


def _open_times(fake_binance: FakeBinance) -> list[int]:
    return [int(row[0]) for row in fake_binance.rows]


async def _saved_open_times(database_session: AsyncSession) -> list[int]:
    """In Binance's milliseconds, oldest first."""
    open_times: list[UtcDateTime] = list(await database_session.scalars(select(Candle.open_time).order_by(Candle.open_time)))
    return [milliseconds(open_time) for open_time in open_times]
