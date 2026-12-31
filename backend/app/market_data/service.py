"""Save and read candles, the one way for every feature, and manage the watchlist.

Only the functions that change the watchlist commit; the others leave it to the caller.
"""

from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import Final

import anyio
import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data import crud, worker_signals
from app.market_data.binance.client import BinanceClient, BinanceClients
from app.market_data.errors import MarketDataError
from app.market_data.models import LoadProblem, Market
from app.market_data.types import (
    MAX_CANDLES_PER_READ,
    MINUTE_LENGTH,
    TIMEFRAME_LENGTHS,
    InstrumentSummary,
    MinuteCandle,
    Timeframe,
    TimeframeCandle,
    TradingPair,
    WatchedInstrument,
    WatchStatus,
)

WATCHLIST_QUOTE_ASSET: Final = "USDT"
# The web gives up on a request after 10 seconds, and Postgres and Valkey need some of them.
MAX_BINANCE_WAIT_SECONDS: Final = 6
# A healthy one is 2 to 3 minutes old: a candle is saved a minute after it ends, by a worker that runs once a minute.
MAX_UP_TO_DATE_AGE: Final = timedelta(minutes=5)

STATUS_OF_PROBLEM: Final[dict[LoadProblem, WatchStatus]] = {
    LoadProblem.NOT_TRADING: WatchStatus.NOT_TRADING,
    LoadProblem.FAILED: WatchStatus.FAILED,
}

log = structlog.get_logger()


async def list_ready_instruments(database_session: AsyncSession) -> list[InstrumentSummary]:
    """In the order they were added."""
    instruments = await crud.select_active_instrument_summaries(database_session)
    return [instrument for instrument in instruments if instrument.is_ready]


async def list_watchlist(database_session: AsyncSession, valkey_client: Redis, *, now: UtcDateTime) -> list[WatchedInstrument]:
    """In the order they were first added."""
    # Asked first, so no transaction is open if Valkey is slow.
    worker_is_running = await worker_signals.worker_is_running(valkey_client)
    instruments = await crud.select_active_instrument_summaries(database_session)

    return [
        WatchedInstrument(
            id=instrument.id,
            symbol=instrument.symbol,
            base_asset=instrument.base_asset,
            quote_asset=instrument.quote_asset,
            market=instrument.market,
            is_ready=instrument.is_ready,
            is_trading=instrument.load_problem is not LoadProblem.NOT_TRADING,
            oldest_open_time=instrument.oldest_open_time,
            newest_open_time=instrument.newest_open_time,
            status=_watch_status(instrument, worker_is_running=worker_is_running, now=now),
            loaded_percent=_loaded_percent(instrument, now=now),
        )
        for instrument in instruments
    ]


async def list_available_pairs(binance_clients: BinanceClients) -> list[TradingPair]:
    """The pairs that can be added to the watchlist. Raises `AppError(EXCHANGE_UNAVAILABLE)` if Binance gives no usable
    answer in time."""
    return await _fetch_watchlist_pairs(binance_clients.values())


async def add_to_watchlist(
    database_session: AsyncSession, binance_clients: BinanceClients, valkey_client: Redis, *, symbol: str, market: Market
) -> None:
    """Commits, then tells the worker to start loading. Changes nothing if the instrument is already on the watchlist.

    Raises `AppError(SYMBOL_NOT_TRADING)` for anything but a pair in `list_available_pairs`, and
    `AppError(EXCHANGE_UNAVAILABLE)` as that does.
    """
    available_pairs = await _fetch_watchlist_pairs([binance_clients[market]])
    trading_pair = next((pair for pair in available_pairs if pair.symbol == symbol), None)
    if trading_pair is None:
        raise AppError(MarketDataError.SYMBOL_NOT_TRADING)

    added_instrument_id = await crud.insert_or_reactivate_instrument_unless_active(
        database_session,
        symbol=trading_pair.symbol,
        base_asset=trading_pair.base_asset,
        quote_asset=trading_pair.quote_asset,
        market=trading_pair.market,
    )
    await database_session.commit()

    if added_instrument_id is None:
        return

    try:
        await worker_signals.announce_added_instrument(valkey_client, added_instrument_id)
    except RedisError:
        # It is saved, so the worker finds it within a minute anyway.
        log.exception("added_instrument_not_announced", instrument_id=added_instrument_id)


async def remove_from_watchlist(database_session: AsyncSession, instrument_id: int) -> None:
    """Commits. The candles stay. Does nothing if it is already gone."""
    await crud.update_instrument_to_inactive(database_session, instrument_id)
    await database_session.commit()


async def save_candles(database_session: AsyncSession, instrument_id: int, candles: Sequence[MinuteCandle]) -> None:
    """Save finished candles. One already saved is left as it is, since a finished candle never changes.

    Raises SQLAlchemy's `IntegrityError` if the instrument doesn't exist or a candle is impossible, such as a high
    below its close.
    """
    if not candles:
        return

    await crud.insert_candles_unless_they_exist(database_session, instrument_id, candles)


async def read_ready_instrument_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: UtcDateTime, max_count: int
) -> list[TimeframeCandle]:
    """`read_candles` for an instrument the chart may show. Raises `AppError(INSTRUMENT_NOT_FOUND)` for any other."""
    instrument = await crud.select_ready_instrument(database_session, instrument_id)
    if instrument is None:
        raise AppError(MarketDataError.INSTRUMENT_NOT_FOUND)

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


async def _fetch_watchlist_pairs(binance_clients: Iterable[BinanceClient]) -> list[TradingPair]:
    trading_pairs: list[TradingPair] = []
    try:
        with anyio.fail_after(MAX_BINANCE_WAIT_SECONDS):
            for binance_client in binance_clients:
                trading_pairs += await binance_client.fetch_trading_pairs()
    except TimeoutError as error:
        log.warning("binance_too_slow")
        raise AppError(MarketDataError.EXCHANGE_UNAVAILABLE) from error

    return [pair for pair in trading_pairs if pair.quote_asset == WATCHLIST_QUOTE_ASSET]


def _watch_status(instrument: InstrumentSummary, *, worker_is_running: bool, now: UtcDateTime) -> WatchStatus:
    if not worker_is_running:
        return WatchStatus.NOT_UPDATING

    if instrument.load_problem is not None:
        return STATUS_OF_PROBLEM[instrument.load_problem]

    if instrument.newest_open_time is None:
        return WatchStatus.WAITING

    if not instrument.is_ready:
        return WatchStatus.LOADING

    is_recent = now - instrument.newest_open_time <= MAX_UP_TO_DATE_AGE
    return WatchStatus.UP_TO_DATE if is_recent else WatchStatus.BEHIND


def _loaded_percent(instrument: InstrumentSummary, *, now: UtcDateTime) -> int:
    if instrument.oldest_open_time is None or instrument.newest_open_time is None:
        return 0

    # At least a minute, or a clock that runs behind could divide by zero.
    whole_length = max(now - instrument.oldest_open_time, MINUTE_LENGTH)
    loaded_length = instrument.newest_open_time - instrument.oldest_open_time
    return min(100 * loaded_length // whole_length, 99)


def _round_down_to_interval(moment: UtcDateTime, interval: timedelta) -> UtcDateTime:
    """12:17:45 becomes 12:17 for an interval of 1 minute, and 12:15 for 5 minutes."""
    return moment - ((moment - UNIX_EPOCH) % interval)
