"""Database queries for candles."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.models import Candle
from app.candles.types import MINUTE_LENGTH, MinuteCandle, TimeframeCandle
from app.core.time import UNIX_EPOCH, UtcDateTime


async def insert_candles_unless_they_exist(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """`candles` must not be empty."""
    statement = insert(Candle).on_conflict_do_nothing(index_elements=[Candle.instrument_id, Candle.open_time])
    new_rows = [{"instrument_id": instrument_id, **asdict(candle)} for candle in candles]

    await database_session.execute(statement, new_rows)


async def select_newest_open_time(database_session: AsyncSession, instrument_id: int) -> UtcDateTime | None:
    """None while it has no candles."""
    statement = select(func.max(Candle.open_time)).select_from(Candle).where(Candle.instrument_id == instrument_id)
    return await database_session.scalar(statement)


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
        .where(and_(Candle.instrument_id == instrument_id, Candle.open_time >= start, Candle.open_time < end))
        .group_by(timeframe_open_time)
        .order_by(timeframe_open_time)
    )
    rows = await database_session.execute(statement)

    return [TimeframeCandle(**row) for row in rows.mappings()]
