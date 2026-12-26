"""Database queries for instruments and candles. No business rules: callers pass symbols already normalized."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import Candle, Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, UNIX_EPOCH, MinuteCandle, TimeframeCandle


async def insert_instrument_unless_it_exists(database_session: AsyncSession, *, symbol: str, market: Market) -> Instrument | None:
    """Insert an instrument, or nothing if it is already there. Returns the new one, or None."""
    insert_unless_it_exists = (
        insert(Instrument)
        .values(symbol=symbol, market=market)
        .on_conflict_do_nothing(index_elements=[Instrument.symbol, Instrument.market])
        .returning(Instrument)
    )
    return await database_session.scalar(insert_unless_it_exists)


async def select_existing_instrument(database_session: AsyncSession, *, symbol: str, market: Market) -> Instrument:
    """Raises `NoResultFound` if there is none."""
    found_instruments = await database_session.scalars(select(Instrument).where(Instrument.symbol == symbol, Instrument.market == market))
    return found_instruments.one()


async def insert_candles_not_saved_yet(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """`candles` must not be empty."""
    await database_session.execute(
        insert(Candle).on_conflict_do_nothing(index_elements=[Candle.instrument_id, Candle.open_time]),
        [{"instrument_id": instrument_id, **asdict(candle)} for candle in candles],
    )


async def select_timeframe_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe_length: timedelta, start: datetime, end: datetime
) -> list[TimeframeCandle]:
    """Build candles from the minutes that open in `start <= open_time < end`, oldest first."""
    minutes = (
        select(func.date_bin(timeframe_length, Candle.open_time, UNIX_EPOCH).label("timeframe_open_time"), Candle)
        .where(Candle.instrument_id == instrument_id, Candle.open_time >= start, Candle.open_time < end)
        .subquery()
    )
    minute = minutes.c
    build_candles = (
        select(
            minute.timeframe_open_time.label("open_time"),
            array_agg(aggregate_order_by(minute.open, minute.open_time.asc()))[1].label("open"),
            func.max(minute.high).label("high"),
            func.min(minute.low).label("low"),
            array_agg(aggregate_order_by(minute.close, minute.open_time.desc()))[1].label("close"),
            func.sum(minute.volume).label("volume"),
            (func.count() == timeframe_length // MINUTE_LENGTH).label("is_complete"),
        )
        .group_by(minute.timeframe_open_time)
        .order_by(minute.timeframe_open_time)
    )
    rows = await database_session.execute(build_candles)
    return [TimeframeCandle(**row) for row in rows.mappings()]
