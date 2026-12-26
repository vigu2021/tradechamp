from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, MinuteCandle, Timeframe, TimeframeCandle
from app.market_data.service import find_or_create_instrument, read_candles, save_candles

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = datetime(2026, 12, 1, tzinfo=UTC)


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
    database_session: AsyncSession, instrument: Instrument, until: datetime, newest_volume: int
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
    first_open_time = datetime(2026, 3, 8, 6, 30, tzinfo=UTC)
    await save_candles(database_session, instrument.id, [_minute(first_open_time + n * MINUTE_LENGTH) for n in range(60)])

    until = datetime(2026, 3, 8, 3, 30, tzinfo=ZoneInfo("America/New_York"))
    candles = await _read(database_session, instrument, until=until, max_count=60)

    assert len(candles) == 60
    assert candles[0].open_time == first_open_time


async def test_a_time_without_a_time_zone_is_refused(database_session: AsyncSession, instrument: Instrument) -> None:
    without_time_zone = MIDNIGHT.replace(tzinfo=None)

    with pytest.raises(ValueError, match="time zone"):
        await _read(database_session, instrument, until=without_time_zone)
    with pytest.raises(ValueError, match="time zone"):
        await save_candles(database_session, instrument.id, [_minute(without_time_zone)])


async def _read(
    database_session: AsyncSession,
    instrument: Instrument,
    timeframe: Timeframe = Timeframe.ONE_MINUTE,
    *,
    until: datetime,
    max_count: int = 10,
) -> list[TimeframeCandle]:
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)


def _minute(open_time: datetime, *, price: int = 100, close: int | None = None, volume: int = 1) -> MinuteCandle:
    """A minute that opens at `price`, moves 1 up and down, and closes at `close`, or where it opened."""
    return MinuteCandle(
        open_time=open_time,
        open=Decimal(price),
        high=Decimal(price + 1),
        low=Decimal(price - 1),
        close=Decimal(price if close is None else close),
        volume=Decimal(volume),
    )
