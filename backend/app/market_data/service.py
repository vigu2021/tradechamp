"""Save and read candles, the one way for every feature. Every function takes the caller's session and never commits."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data import crud
from app.market_data.errors import MarketDataError
from app.market_data.models import Instrument, Market
from app.market_data.types import (
    MAX_CANDLES_PER_READ,
    MINUTE_LENGTH,
    TIMEFRAME_LENGTHS,
    InstrumentSummary,
    MinuteCandle,
    Timeframe,
    TimeframeCandle,
    TradingPair,
)


async def find_or_create_instrument(database_session: AsyncSession, trading_pair: TradingPair, market: Market) -> Instrument:
    normalized_symbol = normalize_symbol(trading_pair.symbol)
    normalized_pair = replace(trading_pair, symbol=normalized_symbol)
    created_instrument = await crud.insert_instrument_unless_it_exists(database_session, normalized_pair, market)
    if created_instrument is not None:
        return created_instrument

    # Postgres 18 has no `ON CONFLICT DO SELECT` (new in 19), so an existing instrument needs a second query.
    return await crud.select_existing_instrument(database_session, symbol=normalized_symbol, market=market)


async def list_active_instruments(database_session: AsyncSession) -> list[InstrumentSummary]:
    """In the order they were added."""
    return await crud.select_active_instrument_summaries(database_session)


async def find_active_instrument(database_session: AsyncSession, instrument_id: int) -> Instrument:
    """Raises `AppError(INSTRUMENT_NOT_FOUND)` if there is none, or it is inactive."""
    instrument = await crud.select_active_instrument(database_session, instrument_id)
    if instrument is None:
        raise AppError(MarketDataError.INSTRUMENT_NOT_FOUND)

    return instrument


async def save_candles(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """Save finished candles. One already saved is left as it is, since a finished candle never changes.

    Raises SQLAlchemy's `IntegrityError` if the instrument doesn't exist or a candle is impossible, such as a high
    below its close.
    """
    if not candles:
        return

    await crud.insert_candles_unless_they_exist(database_session, instrument_id, candles)


async def read_active_instrument_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: UtcDateTime, max_count: int
) -> list[TimeframeCandle]:
    """`read_candles` for an instrument we follow. Raises `AppError(INSTRUMENT_NOT_FOUND)` for any other."""
    instrument = await find_active_instrument(database_session, instrument_id)
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)


async def read_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: UtcDateTime, max_count: int
) -> list[TimeframeCandle]:
    """The last `max_count` candles as they were known at `until`, oldest first.

    Only minutes finished by `until` count, so a backtest never sees the future, and the newest candle can be
    incomplete. A stretch without any minutes is left out, so there can be fewer than `max_count`.

    Raises `ValueError` if `max_count` is not between 1 and `MAX_CANDLES_PER_READ`.
    """
    if not 1 <= max_count <= MAX_CANDLES_PER_READ:
        message = f"max_count must be between 1 and {MAX_CANDLES_PER_READ}"
        raise ValueError(message)

    timeframe_length = TIMEFRAME_LENGTHS[timeframe]

    # The minute `until` falls in isn't finished, so reading stops just before it.
    end = _round_down_to_interval(until, MINUTE_LENGTH)

    # The newest candle is the one holding the last finished minute, and is already one of `max_count`.
    newest_candle_open_time = _round_down_to_interval(end - MINUTE_LENGTH, timeframe_length)
    oldest_candle_open_time = newest_candle_open_time - (max_count - 1) * timeframe_length

    return await crud.select_timeframe_candles(
        database_session, instrument_id, timeframe_length=timeframe_length, start=oldest_candle_open_time, end=end
    )


def normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def _round_down_to_interval(moment: UtcDateTime, interval: timedelta) -> UtcDateTime:
    """12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes."""
    return moment - ((moment - UNIX_EPOCH) % interval)
