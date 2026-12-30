"""Database queries for instruments and candles. No business rules: callers pass symbols already normalized."""

from collections.abc import Sequence
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by, array_agg, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data.models import Candle, Instrument, LoadProblem, Market
from app.market_data.types import MINUTE_LENGTH, InstrumentSummary, MinuteCandle, TimeframeCandle


async def insert_or_reactivate_instrument_unless_active(
    database_session: AsyncSession, *, symbol: str, base_asset: str, quote_asset: str, market: Market
) -> int | None:
    """Insert an instrument, or switch a removed one back on. Returns its ID, or None if it was already active."""
    statement = (
        insert(Instrument)
        .values(symbol=symbol, base_asset=base_asset, quote_asset=quote_asset, market=market)
        .on_conflict_do_update(
            index_elements=[Instrument.symbol, Instrument.market],
            set_={"is_active": True, "is_ready": False, "load_problem": None},
            where=Instrument.is_active.is_(False),
        )
        .returning(Instrument.id)
    )
    return await database_session.scalar(statement)


async def update_instrument_to_inactive(database_session: AsyncSession, instrument_id: int) -> None:
    statement = update(Instrument).where(Instrument.id == instrument_id).values(is_active=False)
    await database_session.execute(statement)


async def update_load_problem_to_failed_unless_it_has_one(database_session: AsyncSession, instrument_ids: Sequence[int]) -> None:
    statement = (
        update(Instrument)
        .where(and_(Instrument.id.in_(instrument_ids), Instrument.load_problem.is_(None)))
        .values(load_problem=LoadProblem.FAILED)
    )
    await database_session.execute(statement)


async def update_load_problem(database_session: AsyncSession, instrument_id: int, load_problem: LoadProblem | None) -> None:
    statement = (
        update(Instrument)
        .where(
            and_(
                Instrument.id == instrument_id,
                # Or a load would write the instrument again for every page.
                Instrument.load_problem.is_distinct_from(load_problem),
            )
        )
        .values(load_problem=load_problem)
    )
    await database_session.execute(statement)


async def update_instrument_to_ready(database_session: AsyncSession, instrument_id: int) -> None:
    """Also clears its problem. Only if the instrument has candles."""
    has_candles = select(Candle.open_time).select_from(Candle).where(Candle.instrument_id == Instrument.id).correlate(Instrument).exists()
    statement = (
        update(Instrument)
        .where(
            and_(
                Instrument.id == instrument_id,
                has_candles,
                # Or every healthy instrument would be written once a minute.
                or_(Instrument.is_ready.is_(False), Instrument.load_problem.is_not(None)),
            )
        )
        .values(is_ready=True, load_problem=None)
    )
    await database_session.execute(statement)


async def select_active_instruments(database_session: AsyncSession) -> list[Instrument]:
    """In the order they were added."""
    statement = select(Instrument).select_from(Instrument).where(Instrument.is_active).order_by(Instrument.id)
    rows = await database_session.scalars(statement)

    return list(rows)


async def select_active_instrument(database_session: AsyncSession, instrument_id: int) -> Instrument | None:
    statement = select(Instrument).select_from(Instrument).where(and_(Instrument.id == instrument_id, Instrument.is_active))
    return await database_session.scalar(statement)


async def select_ready_instrument(database_session: AsyncSession, instrument_id: int) -> Instrument | None:
    statement = (
        select(Instrument).select_from(Instrument).where(and_(Instrument.id == instrument_id, Instrument.is_active, Instrument.is_ready))
    )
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
            Instrument.is_ready,
            Instrument.load_problem,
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
