"""Long work on candles that runs on its own, not inside a request. A job opens and commits its own short sessions."""

from collections.abc import Callable
from dataclasses import dataclass

import httpx2

from app.core.db import DatabaseSessionFactory
from app.core.time import UtcDateTime
from app.market_data import crud
from app.market_data.binance.client import BinanceClient
from app.market_data.models import Market
from app.market_data.service import find_or_create_instrument, normalize_symbol, save_candles
from app.market_data.types import MINUTE_LENGTH, SavedRange


@dataclass(frozen=True, kw_only=True, slots=True)
class BackfillRequest:
    """Load a coin's candles from `start` on. If some are already saved, the load continues after those instead."""

    symbol: str
    market: Market
    start: UtcDateTime


async def backfill_candles(
    database_session_factory: DatabaseSessionFactory,
    http_client: httpx2.AsyncClient,
    request: BackfillRequest,
    *,
    show_progress: Callable[[SavedRange], None],
) -> SavedRange | None:
    """Load candles from Binance, oldest first, up to the last one finished by now. Returns everything saved, or None if
    there is nothing to save yet. Calls `show_progress` after every page.

    The saved candles always stay one unbroken stretch, so this can stop after any page, and the next run continues
    from the newest one. Anything else that saves candles has to keep it unbroken too, or the hole stays hidden.

    Raises `AppError` as `BinanceClient` does, and SQLAlchemy's `IntegrityError` for an impossible candle: see
    `save_candles`. Postgres's message in it names the candle.
    """
    binance_client = BinanceClient(http_client)

    # Before anything is saved, so a symbol we refuse leaves no instrument behind.
    normalized_symbol = normalize_symbol(request.symbol)
    trading_pair = await binance_client.fetch_trading_pair(normalized_symbol, request.market)

    async with database_session_factory() as database_session:
        instrument = await find_or_create_instrument(
            database_session,
            symbol=trading_pair.symbol,
            base_asset=trading_pair.base_asset,
            quote_asset=trading_pair.quote_asset,
            market=request.market,
        )
        saved_range = await crud.select_saved_range(database_session, instrument.id)
        await database_session.commit()

    # Asked once, before the first page, so no page can hold a candle that is still being built.
    last_finished_open_time = await binance_client.fetch_last_finished_open_time(request.market)
    next_open_time = request.start if saved_range is None else saved_range.newest_open_time + MINUTE_LENGTH

    while next_open_time <= last_finished_open_time:
        candles = await binance_client.fetch_candles(normalized_symbol, request.market, start=next_open_time, end=last_finished_open_time)
        if not candles:
            break

        # In a session of its own, so no transaction is open while the next page is on its way.
        async with database_session_factory() as database_session:
            await save_candles(database_session, instrument.id, candles)
            await database_session.commit()

        oldest_open_time = candles[0].open_time if saved_range is None else saved_range.oldest_open_time
        saved_range = SavedRange(oldest_open_time=oldest_open_time, newest_open_time=candles[-1].open_time)
        next_open_time = saved_range.newest_open_time + MINUTE_LENGTH
        show_progress(saved_range)

    return saved_range
