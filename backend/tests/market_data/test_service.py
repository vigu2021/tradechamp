from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import UtcDateTime, to_utc
from app.market_data.models import Instrument, LoadProblem, Market
from app.market_data.service import _loaded_percent, _watch_status, read_candles, save_candles
from app.market_data.types import MINUTE_LENGTH, InstrumentSummary, MinuteCandle, Timeframe, TimeframeCandle, WatchStatus
from tests.market_data.instruments import add_usdt_instrument
from tests.market_data.minute_candles import minute_candle

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))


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
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT, price=100)])

    await save_candles(
        database_session, instrument.id, [minute_candle(MIDNIGHT, price=200), minute_candle(MIDNIGHT + MINUTE_LENGTH, price=300)]
    )

    candles = await _read(database_session, instrument, until=MIDNIGHT + 2 * MINUTE_LENGTH)
    assert [candle.open for candle in candles] == [100, 300]


async def test_saving_no_candles_does_nothing(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [])

    assert await _read(database_session, instrument, until=MIDNIGHT) == []


async def test_saving_leaves_the_commit_to_the_caller(database_session: AsyncSession, instrument: Instrument) -> None:
    instrument_id = instrument.id
    await database_session.commit()
    await save_candles(database_session, instrument_id, [minute_candle(MIDNIGHT)])

    await database_session.rollback()

    assert (
        await read_candles(database_session, instrument_id, timeframe=Timeframe.ONE_MINUTE, until=MIDNIGHT + MINUTE_LENGTH, max_count=10)
        == []
    )


async def test_a_larger_candle_combines_its_minutes(database_session: AsyncSession, instrument: Instrument) -> None:
    """Saved out of order, so the open and close can only be right if they follow the time."""
    minutes = [
        minute_candle(MIDNIGHT + 4 * MINUTE_LENGTH, price=103, close=104, volume=5),
        minute_candle(MIDNIGHT + 1 * MINUTE_LENGTH, price=150, volume=2),
        minute_candle(MIDNIGHT, price=100, close=101, volume=1),
        minute_candle(MIDNIGHT + 3 * MINUTE_LENGTH, price=50, volume=4),
        minute_candle(MIDNIGHT + 2 * MINUTE_LENGTH, price=102, volume=3),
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
    await save_candles(
        database_session, instrument.id, [minute_candle(first_open_time + n * MINUTE_LENGTH) for n in range(2 * minute_count)]
    )

    candles = await _read(database_session, instrument, timeframe, until=MIDNIGHT + length)

    assert [(candle.open_time, candle.is_complete) for candle in candles] == [(first_open_time, True), (MIDNIGHT, True)]
    assert [candle.volume for candle in candles] == [minute_count] * 2


async def test_a_candle_with_a_missing_minute_is_incomplete(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT + n * MINUTE_LENGTH) for n in (0, 1, 3, 4)])

    [candle] = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=MIDNIGHT + timedelta(minutes=5))

    assert candle.is_complete is False


async def test_a_stretch_without_minutes_is_left_out(database_session: AsyncSession, instrument: Instrument) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT), minute_candle(MIDNIGHT + 3 * MINUTE_LENGTH)])

    candles = await _read(database_session, instrument, until=MIDNIGHT + 4 * MINUTE_LENGTH)

    assert [candle.open_time for candle in candles] == [MIDNIGHT, MIDNIGHT + 3 * MINUTE_LENGTH]


async def test_only_minutes_finished_by_then_are_read(database_session: AsyncSession, instrument: Instrument) -> None:
    """At 00:02:59 the minute that opened at 00:02 isn't over, so a backtest standing there must not see it."""
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT + n * MINUTE_LENGTH, price=100 + n) for n in range(5)])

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
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT + n * MINUTE_LENGTH) for n in range(20)])

    candles = await _read(database_session, instrument, Timeframe.FIVE_MINUTES, until=until, max_count=2)

    assert [(candle.open_time, candle.volume) for candle in candles] == [
        (MIDNIGHT + timedelta(minutes=10), 5),
        (MIDNIGHT + timedelta(minutes=15), newest_volume),
    ]


async def test_one_instrument_never_shows_anothers_candles(database_session: AsyncSession, instrument: Instrument) -> None:
    other_instrument = await add_usdt_instrument(database_session, "ETH", Market.PERP)
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT, price=100)])
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT + MINUTE_LENGTH, price=100)])
    await save_candles(database_session, other_instrument.id, [minute_candle(MIDNIGHT, price=200)])

    candles = await _read(database_session, other_instrument, until=MIDNIGHT + 2 * MINUTE_LENGTH)

    assert [(candle.open_time, candle.open, candle.volume) for candle in candles] == [(MIDNIGHT, 200, 1)]


@pytest.mark.parametrize("max_count", [0, 1001])
async def test_reading_too_few_or_too_many_candles_is_refused(
    database_session: AsyncSession, instrument: Instrument, max_count: int
) -> None:
    with pytest.raises(ValueError, match="max_count"):
        await _read(database_session, instrument, until=MIDNIGHT, max_count=max_count)


@pytest.mark.parametrize("max_count", [1, 1000])
async def test_the_smallest_and_largest_count_are_accepted(database_session: AsyncSession, instrument: Instrument, max_count: int) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT)])

    assert len(await _read(database_session, instrument, until=MIDNIGHT + MINUTE_LENGTH, max_count=max_count)) == 1


async def test_reading_across_a_clock_change_misses_nothing(database_session: AsyncSession, instrument: Instrument) -> None:
    """New York's clocks jump from 02:00 to 03:00 on this day, so 03:30 there is 07:30 UTC."""
    first_open_time = to_utc(datetime(2026, 3, 8, 6, 30, tzinfo=UTC))
    await save_candles(database_session, instrument.id, [minute_candle(first_open_time + n * MINUTE_LENGTH) for n in range(60)])

    until = to_utc(datetime(2026, 3, 8, 3, 30, tzinfo=ZoneInfo("America/New_York")))
    candles = await _read(database_session, instrument, until=until, max_count=60)

    assert len(candles) == 60
    assert candles[0].open_time == first_open_time


@pytest.mark.parametrize(
    ("load_problem", "is_ready", "newest_minutes_ago", "status"),
    [
        (LoadProblem.NOT_TRADING, True, 2, WatchStatus.NOT_TRADING),
        (LoadProblem.FAILED, False, None, WatchStatus.FAILED),
        (None, True, 5, WatchStatus.UP_TO_DATE),
        (None, True, 6, WatchStatus.BEHIND),
        (None, False, None, WatchStatus.WAITING),
        (None, False, 2, WatchStatus.LOADING),
    ],
)
def test_the_status_is_the_first_that_fits(
    load_problem: LoadProblem | None, is_ready: bool, newest_minutes_ago: int | None, status: WatchStatus
) -> None:
    newest_open_time = None if newest_minutes_ago is None else MIDNIGHT - newest_minutes_ago * MINUTE_LENGTH
    instrument = _summary(is_ready=is_ready, load_problem=load_problem, newest_open_time=newest_open_time)

    assert _watch_status(instrument, worker_is_running=True, now=MIDNIGHT) is status
    assert _watch_status(instrument, worker_is_running=False, now=MIDNIGHT) is WatchStatus.NOT_UPDATING


@pytest.mark.parametrize(
    ("oldest_minutes_ago", "newest_minutes_ago", "percent"),
    [(None, None, 0), (1000, 1000, 0), (1000, 601, 39), (1000, 600, 40), (1000, 2, 99), (100_000, 0, 99), (0, 0, 0)],
    ids=["no candles", "first candle", "rounds down", "exact", "nearly done", "never 100", "clock behind"],
)
def test_the_percentage_counts_from_its_first_candle_to_now(
    oldest_minutes_ago: int | None, newest_minutes_ago: int | None, percent: int
) -> None:
    oldest_open_time = None if oldest_minutes_ago is None else MIDNIGHT - oldest_minutes_ago * MINUTE_LENGTH
    newest_open_time = None if newest_minutes_ago is None else MIDNIGHT - newest_minutes_ago * MINUTE_LENGTH
    instrument = _summary(oldest_open_time=oldest_open_time, newest_open_time=newest_open_time)

    assert _loaded_percent(instrument, now=MIDNIGHT) == percent


async def _read(
    database_session: AsyncSession,
    instrument: Instrument,
    timeframe: Timeframe = Timeframe.ONE_MINUTE,
    *,
    until: UtcDateTime,
    max_count: int = 10,
) -> list[TimeframeCandle]:
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)


def _summary(
    *,
    is_ready: bool = False,
    load_problem: LoadProblem | None = None,
    oldest_open_time: UtcDateTime | None = None,
    newest_open_time: UtcDateTime | None = None,
) -> InstrumentSummary:
    return InstrumentSummary(
        id=1,
        symbol="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        market=Market.PERP,
        is_ready=is_ready,
        load_problem=load_problem,
        oldest_open_time=oldest_open_time,
        newest_open_time=newest_open_time,
        last_price=None,
        price_24h_ago=None,
    )
