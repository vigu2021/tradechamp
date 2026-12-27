"""Load an instrument's past candles from Binance, and the minutes missed since the last time."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

import sqlalchemy.exc
import structlog

from app.core.db import DatabaseSessionFactory
from app.market_data import crud
from app.market_data.binance import BinanceClient
from app.market_data.models import Market
from app.market_data.schemas import MINUTE_LENGTH, ImpossibleCandleError, MinuteCandle, SavedRange

log = structlog.get_logger()


async def backfill_candles(
    database_session_factory: DatabaseSessionFactory,
    binance_client: BinanceClient,
    *,
    symbol: str,
    market: Market,
    history_length: timedelta,
) -> AsyncIterator[SavedRange]:
    """Load candles up to now and `history_length` back, or to the coin's first one. Gives the saved range after
    every page. Takes a normalized symbol.

    The saved candles always stay one unbroken stretch, so this can stop after any page, and the next run continues
    from its two ends. Anything else that saves candles has to keep it unbroken too, or the hole stays hidden.

    Raises `AppError` as `BinanceClient` does, and `ImpossibleCandleError`.
    """
    # Before anything is saved, so a symbol we refuse leaves no instrument behind.
    await binance_client.check_symbol_is_trading(symbol, market)

    instrument_id = await _find_or_create_instrument(database_session_factory, symbol, market)
    saved_range = await _find_saved_range(database_session_factory, instrument_id)

    if saved_range is None:
        newest_candles = await binance_client.fetch_newest_finished_candles(symbol, market)
        if not newest_candles:
            return
        await _save_page(database_session_factory, instrument_id, newest_candles)
        saved_range = SavedRange(oldest_open_time=newest_candles[0].open_time, newest_open_time=newest_candles[-1].open_time)
    yield saved_range

    loader = _CandleLoader(database_session_factory, binance_client, instrument_id, symbol, market, saved_range)

    async for saved_range in loader.catch_up():
        yield saved_range

    async for saved_range in loader.load_older(history_length):
        yield saved_range

    # A full load takes minutes, which are missing by now.
    async for saved_range in loader.catch_up():
        yield saved_range


@dataclass
class _CandleLoader:
    """Extends what is saved of one instrument, page by page. No database session is open while it waits for Binance."""

    database_session_factory: DatabaseSessionFactory
    binance_client: BinanceClient
    instrument_id: int
    symbol: str
    market: Market
    saved_range: SavedRange

    async def catch_up(self) -> AsyncIterator[SavedRange]:
        """Oldest first: stopping halfway then leaves the missing minutes at the end, never a hole in the middle."""
        while True:
            next_open_time = self.saved_range.newest_open_time + MINUTE_LENGTH
            candles = await self.binance_client.fetch_finished_candles_from(self.symbol, self.market, next_open_time)
            if not candles:
                return

            await _save_page(self.database_session_factory, self.instrument_id, candles)
            self.saved_range = replace(self.saved_range, newest_open_time=candles[-1].open_time)
            yield self.saved_range

    async def load_older(self, history_length: timedelta) -> AsyncIterator[SavedRange]:
        history_start = self.saved_range.newest_open_time - history_length

        while self.saved_range.oldest_open_time > history_start:
            candles = await self.binance_client.fetch_candles_before(self.symbol, self.market, self.saved_range.oldest_open_time)
            if not candles:
                return

            await _save_page(self.database_session_factory, self.instrument_id, candles)
            self.saved_range = replace(self.saved_range, oldest_open_time=candles[0].open_time)
            yield self.saved_range


async def _find_or_create_instrument(database_session_factory: DatabaseSessionFactory, symbol: str, market: Market) -> int:
    """Returns the instrument's ID."""
    async with database_session_factory() as database_session:
        instrument = await crud.insert_instrument_unless_it_exists(database_session, symbol=symbol, market=market)
        if instrument is None:
            instrument = await crud.select_existing_instrument(database_session, symbol=symbol, market=market)
        await database_session.commit()

    return instrument.id


async def _find_saved_range(database_session_factory: DatabaseSessionFactory, instrument_id: int) -> SavedRange | None:
    async with database_session_factory() as database_session:
        return await crud.select_saved_range(database_session, instrument_id)


async def _save_page(database_session_factory: DatabaseSessionFactory, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """Commits the page, or saves none of it and raises `ImpossibleCandleError`."""
    try:
        async with database_session_factory() as database_session:
            await crud.insert_candles_unless_they_exist(database_session, instrument_id, candles)
            await database_session.commit()
    except sqlalchemy.exc.IntegrityError as error:
        impossible_candle = await _find_impossible_candle(database_session_factory, instrument_id, candles)
        if impossible_candle is None:
            raise
        log.exception("impossible_candle_refused", instrument_id=instrument_id, open_time=str(impossible_candle.open_time))
        raise ImpossibleCandleError(impossible_candle.open_time) from error


async def _find_impossible_candle(
    database_session_factory: DatabaseSessionFactory, instrument_id: int, candles: Sequence[MinuteCandle]
) -> MinuteCandle | None:
    """Postgres doesn't say which candle of a page it refused, so this tries them one by one. It never commits."""
    async with database_session_factory() as database_session:
        for candle in candles:
            try:
                await crud.insert_candles_unless_they_exist(database_session, instrument_id, [candle])
            except sqlalchemy.exc.IntegrityError:
                return candle
    return None
