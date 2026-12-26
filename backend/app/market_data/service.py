"""Save and read candles, the one way for every feature. Every function takes the caller's session and never commits."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data import crud
from app.market_data.models import Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, TIMEFRAME_LENGTHS, UNIX_EPOCH, MinuteCandle, Timeframe, TimeframeCandle

MAX_CANDLES_PER_READ: Final = 1000


async def find_or_create_instrument(database_session: AsyncSession, *, symbol: str, market: Market) -> Instrument:
    normalized_symbol = symbol.strip().upper()
    created_instrument = await crud.insert_instrument_unless_it_exists(database_session, symbol=normalized_symbol, market=market)
    if created_instrument is not None:
        return created_instrument
    return await crud.select_existing_instrument(database_session, symbol=normalized_symbol, market=market)


async def save_candles(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """Save finished candles. One already saved is left as it is, since a finished candle never changes.

    Raises `ValueError` if an open time has no time zone, and SQLAlchemy's `IntegrityError` if the instrument doesn't
    exist or a candle is impossible, such as a high below its close.
    """
    if not candles:
        return

    for candle in candles:
        _require_time_zone(candle.open_time)

    await crud.insert_candles_not_saved_yet(database_session, instrument_id, candles)


async def read_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: datetime, max_count: int
) -> list[TimeframeCandle]:
    """The last `max_count` candles as they were known at `until`, oldest first.

    Only minutes finished by `until` count, so a backtest never sees the future, and the newest candle can be
    incomplete. A stretch without any minutes is left out, so there can be fewer than `max_count`.

    Raises `ValueError` if `max_count` is not between 1 and `MAX_CANDLES_PER_READ`, or `until` has no time zone.
    """
    if not 1 <= max_count <= MAX_CANDLES_PER_READ:
        message = f"max_count must be between 1 and {MAX_CANDLES_PER_READ}"
        raise ValueError(message)
    _require_time_zone(until)

    timeframe_length = TIMEFRAME_LENGTHS[timeframe]
    until_utc = until.astimezone(UTC)
    end = until_utc - (until_utc - UNIX_EPOCH) % MINUTE_LENGTH
    newest_open_time = end - MINUTE_LENGTH
    newest_open_time -= (newest_open_time - UNIX_EPOCH) % timeframe_length

    return await crud.select_timeframe_candles(
        database_session,
        instrument_id,
        timeframe_length=timeframe_length,
        start=newest_open_time - (max_count - 1) * timeframe_length,
        end=end,
    )


def _require_time_zone(moment: datetime) -> None:
    if moment.utcoffset() is None:
        message = "A time needs a time zone"
        raise ValueError(message)
