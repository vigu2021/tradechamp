"""Load, save and read candles, the one way for every feature.

Every function takes the caller's session and never commits, except `backfill_last_five_years`, a whole job of its own.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import timedelta
from typing import Final

import httpx2
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DatabaseSessionFactory
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data import crud
from app.market_data.backfill import backfill_candles
from app.market_data.binance import BinanceClient
from app.market_data.models import Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, TIMEFRAME_LENGTHS, MinuteCandle, SavedRange, Timeframe, TimeframeCandle

MAX_CANDLES_PER_READ: Final = 1000
FIVE_YEARS: Final = timedelta(days=5 * 365)


def backfill_last_five_years(
    database_session_factory: DatabaseSessionFactory, http_client: httpx2.AsyncClient, *, symbol: str, market: Market
) -> AsyncIterator[SavedRange]:
    """Load what is missing of the last 5 years: see `backfill_candles` for what it gives and raises."""
    return backfill_candles(
        database_session_factory, BinanceClient(http_client), symbol=_normalize_symbol(symbol), market=market, history_length=FIVE_YEARS
    )


async def find_or_create_instrument(database_session: AsyncSession, *, symbol: str, market: Market) -> Instrument:
    normalized_symbol = _normalize_symbol(symbol)
    created_instrument = await crud.insert_instrument_unless_it_exists(database_session, symbol=normalized_symbol, market=market)
    if created_instrument is not None:
        return created_instrument

    # Postgres 18 has no `ON CONFLICT DO SELECT` (new in 19), so an existing instrument needs a second query.
    return await crud.select_existing_instrument(database_session, symbol=normalized_symbol, market=market)


async def save_candles(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """Save finished candles. One already saved is left as it is, since a finished candle never changes.

    Raises SQLAlchemy's `IntegrityError` if the instrument doesn't exist or a candle is impossible, such as a high
    below its close.
    """
    if not candles:
        return

    await crud.insert_candles_unless_they_exist(database_session, instrument_id, candles)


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


def _normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def _round_down_to_interval(moment: UtcDateTime, interval: timedelta) -> UtcDateTime:
    """12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes."""
    return moment - ((moment - UNIX_EPOCH) % interval)
