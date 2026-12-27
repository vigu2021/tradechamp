"""Load, save and read candles, the one way for every feature.

Every function takes the caller's session and never commits, except `backfill_last_five_years`: a whole job of its own,
which opens a short session for each page.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Final

import httpx2
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DatabaseSessionFactory
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data import crud
from app.market_data.binance_client import BinanceClient
from app.market_data.models import Instrument, Market
from app.market_data.schemas import MINUTE_LENGTH, TIMEFRAME_LENGTHS, MinuteCandle, SavedRange, Timeframe, TimeframeCandle

MAX_CANDLES_PER_READ: Final = 1000
FIVE_YEARS: Final = timedelta(days=5 * 365)


async def backfill_last_five_years(
    database_session_factory: DatabaseSessionFactory,
    http_client: httpx2.AsyncClient,
    *,
    symbol: str,
    market: Market,
    show_progress: Callable[[SavedRange], None],
) -> SavedRange | None:
    """Load candles from Binance up to now and 5 years back, or to the coin's first one. Returns everything saved, or
    None if there is nothing to save yet. Calls `show_progress` before it goes on from what is saved, and after every page.

    The saved candles always stay one unbroken stretch, so this can stop after any page, and the next run continues
    from its two ends. Anything else that saves candles has to keep it unbroken too, or the hole stays hidden.

    Raises `AppError` as `BinanceClient` does, and SQLAlchemy's `IntegrityError` for an impossible candle: see
    `save_candles`. Postgres's message in it names the candle.
    """
    binance_client = BinanceClient(http_client)

    # Before anything is saved, so a symbol we refuse leaves no instrument behind.
    normalized_symbol = _normalize_symbol(symbol)
    await binance_client.check_symbol_is_trading(normalized_symbol, market)

    async with database_session_factory() as database_session:
        instrument = await find_or_create_instrument(database_session, symbol=normalized_symbol, market=market)
        saved_range = await crud.select_saved_range(database_session, instrument.id)
        await database_session.commit()

    if saved_range is None:
        newest_candles = await binance_client.fetch_newest_finished_candles(instrument.symbol, instrument.market)
        if not newest_candles:
            return None
        await _save_page(database_session_factory, instrument, newest_candles)
        saved_range = SavedRange(oldest_open_time=newest_candles[0].open_time, newest_open_time=newest_candles[-1].open_time)
    show_progress(saved_range)

    saved_range = await _load_newer_candles(database_session_factory, binance_client, instrument, saved_range, show_progress)
    saved_range = await _load_older_candles(database_session_factory, binance_client, instrument, saved_range, show_progress)

    # A full load takes minutes, which are missing by now.
    return await _load_newer_candles(database_session_factory, binance_client, instrument, saved_range, show_progress)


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


async def _load_newer_candles(
    database_session_factory: DatabaseSessionFactory,
    binance_client: BinanceClient,
    instrument: Instrument,
    saved_range: SavedRange,
    show_progress: Callable[[SavedRange], None],
) -> SavedRange:
    """Oldest first: stopping halfway then leaves the missing minutes at the end, never a hole in the middle."""
    while True:
        next_open_time = saved_range.newest_open_time + MINUTE_LENGTH
        candles = await binance_client.fetch_finished_candles_from(instrument.symbol, instrument.market, next_open_time)
        if not candles:
            return saved_range

        await _save_page(database_session_factory, instrument, candles)
        saved_range = replace(saved_range, newest_open_time=candles[-1].open_time)
        show_progress(saved_range)


async def _load_older_candles(
    database_session_factory: DatabaseSessionFactory,
    binance_client: BinanceClient,
    instrument: Instrument,
    saved_range: SavedRange,
    show_progress: Callable[[SavedRange], None],
) -> SavedRange:
    history_start = saved_range.newest_open_time - FIVE_YEARS

    while saved_range.oldest_open_time > history_start:
        candles = await binance_client.fetch_candles_before(instrument.symbol, instrument.market, saved_range.oldest_open_time)
        if not candles:
            return saved_range

        await _save_page(database_session_factory, instrument, candles)
        saved_range = replace(saved_range, oldest_open_time=candles[0].open_time)
        show_progress(saved_range)

    return saved_range


async def _save_page(database_session_factory: DatabaseSessionFactory, instrument: Instrument, candles: Sequence[MinuteCandle]) -> None:
    """In a session of its own, so no transaction is open while the next page is on its way."""
    async with database_session_factory() as database_session:
        await save_candles(database_session, instrument.id, candles)
        await database_session.commit()


def _normalize_symbol(symbol: str) -> str:
    return symbol.strip().upper()


def _round_down_to_interval(moment: UtcDateTime, interval: timedelta) -> UtcDateTime:
    """12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes."""
    return moment - ((moment - UNIX_EPOCH) % interval)
