"""List the instruments we follow, and manage the watchlist.

Only the functions that change the watchlist commit; the others leave it to the caller.
"""

from collections.abc import Iterable
from datetime import timedelta
from typing import Final

import anyio
import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.types import MINUTE_LENGTH
from app.core.errors.codes import AppError
from app.core.time import UtcDateTime
from app.instruments import crud, worker_signals
from app.instruments.binance.client import BinanceClient, BinanceClients
from app.instruments.coin_news import publish_coins_changed
from app.instruments.errors import InstrumentError
from app.instruments.live_minutes import channel_name, read_message
from app.instruments.models import Instrument, LoadProblem, Market
from app.instruments.types import InstrumentSummary, LiveMinute, TradingPair, WatchedInstrument, WatchStatus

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


async def read_ready_instrument(database_session: AsyncSession, instrument_id: int) -> Instrument:
    """Raises `AppError(INSTRUMENT_NOT_FOUND)` for one we don't follow, or that hasn't caught up yet."""
    instrument = await crud.select_ready_instrument(database_session, instrument_id)
    if instrument is None:
        raise AppError(InstrumentError.INSTRUMENT_NOT_FOUND)

    return instrument


def live_price_channel(instrument: InstrumentSummary) -> str:
    """Where `PriceFeed` sends its prices. `read_live_minutes` reads them."""
    return channel_name(instrument.market, instrument.symbol)


def read_live_minutes(text: str) -> list[LiveMinute]:
    """Oldest first. The last one is usually still changing."""
    return read_message(text)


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
            is_trading=instrument.is_trading,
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
    database_session: AsyncSession, valkey_client: Redis, binance_clients: BinanceClients, *, symbol: str, market: Market
) -> None:
    """Commits. The worker finds it within a minute. Changes nothing if the instrument is already on the watchlist.

    Raises `AppError(SYMBOL_NOT_TRADING)` for anything but a pair in `list_available_pairs`, and
    `AppError(EXCHANGE_UNAVAILABLE)` as that does.
    """
    available_pairs = await _fetch_watchlist_pairs([binance_clients[market]])
    trading_pair = next((pair for pair in available_pairs if pair.symbol == symbol), None)
    if trading_pair is None:
        raise AppError(InstrumentError.SYMBOL_NOT_TRADING)

    await crud.insert_or_reactivate_instrument_unless_active(
        database_session,
        symbol=trading_pair.symbol,
        base_asset=trading_pair.base_asset,
        quote_asset=trading_pair.quote_asset,
        market=trading_pair.market,
    )
    await database_session.commit()
    await publish_coins_changed(valkey_client)


async def remove_from_watchlist(database_session: AsyncSession, valkey_client: Redis, instrument_id: int) -> None:
    """Commits. The candles stay. Does nothing if it is already gone."""
    await crud.update_instrument_to_inactive(database_session, instrument_id)
    await database_session.commit()
    await publish_coins_changed(valkey_client)


async def _fetch_watchlist_pairs(binance_clients: Iterable[BinanceClient]) -> list[TradingPair]:
    trading_pairs: list[TradingPair] = []
    try:
        with anyio.fail_after(MAX_BINANCE_WAIT_SECONDS):
            for binance_client in binance_clients:
                trading_pairs += await binance_client.fetch_trading_pairs()
    except TimeoutError as error:
        log.warning("binance_too_slow")
        raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE) from error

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
