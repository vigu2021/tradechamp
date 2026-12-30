"""Database queries for instruments and candles. No business rules: callers pass symbols already normalized."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data.models import Candle, Instrument, Market
from app.market_data.types import MINUTE_LENGTH, InstrumentSummary, MinuteCandle, SavedRange, TimeframeCandle


async def insert_instrument_unless_it_exists(
    database_session: AsyncSession, *, symbol: str, base_asset: str, quote_asset: str, market: Market
) -> Instrument | None:
    """Insert an instrument, or nothing if it is already there. Returns the new one, or None."""
    statement = (
        insert(Instrument)
        .values(symbol=symbol, base_asset=base_asset, quote_asset=quote_asset, market=market)
        .on_conflict_do_nothing(index_elements=[Instrument.symbol, Instrument.market])
        .returning(Instrument)
    )
    return await database_session.scalar(statement)


async def select_existing_instrument(database_session: AsyncSession, *, symbol: str, market: Market) -> Instrument:
    """Raises `NoResultFound` if there is none."""
    statement = select(Instrument).select_from(Instrument).where(Instrument.symbol == symbol, Instrument.market == market)
    rows = await database_session.execute(statement)

    return rows.scalar_one()


async def select_active_instrument(database_session: AsyncSession, instrument_id: int) -> Instrument | None:
    statement = select(Instrument).select_from(Instrument).where(Instrument.id == instrument_id, Instrument.is_active)
    return await database_session.scalar(statement)


async def select_active_instrument_summaries(database_session: AsyncSession) -> list[InstrumentSummary]:
    """In the order they were added."""
    own_candles = Candle.instrument_id == Instrument.id
    oldest_open_time = select(func.min(Candle.open_time)).select_from(Candle).where(own_candles).correlate(Instrument)
    newest_open_time = select(func.max(Candle.open_time)).select_from(Candle).where(own_candles).correlate(Instrument)
    last_price = (
        select(Candle.close).select_from(Candle).where(own_candles).order_by(Candle.open_time.desc()).limit(1).correlate(Instrument)
    )

    a_day_before_newest = newest_open_time.scalar_subquery() - timedelta(hours=24)
    price_24h_ago = last_price.where(Candle.open_time <= a_day_before_newest)

    statement = (
        select(
            Instrument.id,
            Instrument.symbol,
            Instrument.base_asset,
            Instrument.quote_asset,
            Instrument.market,
            oldest_open_time.scalar_subquery().label("oldest_open_time"),
            newest_open_time.scalar_subquery().label("newest_open_time"),
            last_price.scalar_subquery().label("last_price"),
            price_24h_ago.scalar_subquery().label("price_24h_ago"),
        )
        .select_from(Instrument)
        .where(Instrument.is_active)
        .order_by(Instrument.id)
    )
    rows = await database_session.execute(statement)

    return [InstrumentSummary(**row) for row in rows.mappings()]


async def insert_candles_unless_they_exist(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """`candles` must not be empty."""
    statement = insert(Candle).on_conflict_do_nothing(index_elements=[Candle.instrument_id, Candle.open_time])
    new_rows = [{"instrument_id": instrument_id, **asdict(candle)} for candle in candles]

    await database_session.execute(statement, new_rows)


async def select_saved_range(database_session: AsyncSession, instrument_id: int) -> SavedRange | None:
    statement = (
        select(func.min(Candle.open_time), func.max(Candle.open_time)).select_from(Candle).where(Candle.instrument_id == instrument_id)
    )
    rows = await database_session.execute(statement)
    oldest_open_time, newest_open_time = rows.one()

    if oldest_open_time is None or newest_open_time is None:
        return None
    return SavedRange(oldest_open_time=oldest_open_time, newest_open_time=newest_open_time)


async def select_timeframe_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe_length: timedelta, start: UtcDateTime, end: UtcDateTime
) -> list[TimeframeCandle]:
    """Build candles from the minutes that open in `start <= open_time < end`, oldest first."""
    timeframe_open_time = func.date_bin(timeframe_length, Candle.open_time, UNIX_EPOCH)
    expected_minute_count = timeframe_length // MINUTE_LENGTH

    # Postgres can't pick a group's first or last value directly, so sort the values by time and take number 1.
    first_open = array_agg(aggregate_order_by(Candle.open, Candle.open_time.asc()))[1]
    last_close = array_agg(aggregate_order_by(Candle.close, Candle.open_time.desc()))[1]

    statement = (
        select(
            timeframe_open_time.label("open_time"),
            first_open.label("open"),
            func.max(Candle.high).label("high"),
            func.min(Candle.low).label("low"),
            last_close.label("close"),
            func.sum(Candle.volume).label("volume"),
            (func.count() == expected_minute_count).label("is_complete"),
        )
        .select_from(Candle)
        .where(Candle.instrument_id == instrument_id)
        .where(Candle.open_time >= start, Candle.open_time < end)
        .group_by(timeframe_open_time)
        .order_by(timeframe_open_time)
    )
    rows = await database_session.execute(statement)

    return [TimeframeCandle(**row) for row in rows.mappings()]
