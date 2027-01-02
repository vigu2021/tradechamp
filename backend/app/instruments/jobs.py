"""Long work on candles and live prices that runs on its own, not inside a request. A job opens and commits its own short
sessions."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx2
import structlog
from anyio import Event, create_task_group, current_time, move_on_after, sleep
from anyio.abc import TaskGroup
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.candles.service import read_newest_open_time, save_candles
from app.candles.types import MINUTE_LENGTH, MinuteCandle
from app.core.channel_listener import publish
from app.core.db import DatabaseSessionFactory
from app.core.errors.codes import AppError
from app.core.time import UtcDateTime, to_utc
from app.instruments import crud, worker_signals
from app.instruments.binance.client import MAX_CANDLES_PER_PAGE, BinanceClient, BinanceClients, create_binance_clients
from app.instruments.binance.stream import MinuteStream, open_minute_stream
from app.instruments.coin_news import publish_coins_changed
from app.instruments.errors import InstrumentError
from app.instruments.live_minutes import RECENT_MINUTES, RecentMinutes, channel_name
from app.instruments.models import Instrument, LoadProblem, Market

FIRST_LOAD_LENGTH: Final = timedelta(days=5 * 365)
# After the minute starts, so a clock that runs a little fast doesn't make every update a minute late.
UPDATE_DELAY_SECONDS: Final = 2

FEED_RETRY_WAITS_SECONDS: Final = (1, 2, 4, 8, 16, 30)
SECONDS_BETWEEN_COIN_READS: Final = 60
# A quiet coin goes out again after this, so a chart can tell it from a feed that stopped.
QUIET_COIN_SECONDS: Final = 1
SECONDS_BETWEEN_QUIET_COIN_CHECKS: Final = 0.25
VALKEY_RETRY_SECONDS: Final = 1
# Also a minute without any trade brings a message, about 3 seconds after it ended.
MAX_COIN_SILENCE_SECONDS: Final = 120
MAX_FEED_SILENCE_SECONDS: Final = 90

log = structlog.get_logger()


async def run_candle_jobs(database_session_factory: DatabaseSessionFactory, http_client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    """Saves candles and sends live prices, until it is cancelled. Both use the same Binance clients, so together they stay
    within its limit. Only one may run per database."""
    binance_clients = create_binance_clients(http_client)
    async with create_task_group() as task_group:
        task_group.start_soon(CandleWorker(database_session_factory, binance_clients, valkey_client).run)
        for market, binance_client in binance_clients.items():
            task_group.start_soon(PriceFeed(market, database_session_factory, binance_client, valkey_client).run)


class CandleWorker:
    """Keeps the candles of every active instrument up to date.

    The saved candles of an instrument always stay one unbroken stretch, so this can be stopped at any moment, and the
    next update continues from the newest one. Anything else that saves candles has to keep it unbroken too, or the hole
    stays hidden.
    """

    def __init__(self, database_session_factory: DatabaseSessionFactory, binance_clients: BinanceClients, valkey_client: Redis) -> None:
        self._database_session_factory = database_session_factory
        self._valkey_client = valkey_client
        self._binance_clients = binance_clients
        self._updating_instrument_ids: set[int] = set()

    async def run(self) -> None:
        """Updates everything at the start and after every minute, until it is cancelled. That is also how an added
        instrument is found."""
        async with create_task_group() as task_group:
            while True:
                # Not waited for, since a first load takes many minutes.
                task_group.start_soon(self._update_all_or_log_failure)
                try:
                    await worker_signals.renew_heartbeat(self._valkey_client)
                except RedisError:
                    log.exception("heartbeat_not_renewed")

                await sleep(_seconds_until_next_update(to_utc(datetime.now(UTC))))

    async def update_all_instruments(self) -> None:
        async with self._database_session_factory() as database_session:
            instruments = await crud.select_active_instruments(database_session)

        async with create_task_group() as task_group:
            for market in Market:
                market_instruments = [instrument for instrument in instruments if instrument.market is market]
                task_group.start_soon(self._update_market, market, market_instruments)

    async def _update_all_or_log_failure(self) -> None:
        """An update can fail before it starts, such as with Postgres down: the worker goes on, and tries again the next minute."""
        try:
            await self.update_all_instruments()
        except Exception:
            log.exception("update_failed")

    async def _update_market(self, market: Market, instruments: Sequence[Instrument]) -> None:
        """Every instrument is on this market. One that is still being updated is left to that update."""
        idle_instruments = [instrument for instrument in instruments if instrument.id not in self._updating_instrument_ids]
        if not idle_instruments:
            return

        try:
            trading_pairs = await self._binance_clients[market].fetch_trading_pairs()
            last_finished_open_time = await self._binance_clients[market].fetch_last_finished_open_time()
        except Exception:
            # Not noted as a problem of its instruments, since nothing new is known about them.
            log.exception("market_update_failed", market=market)
            return

        trading_symbols = {trading_pair.symbol for trading_pair in trading_pairs}
        async with create_task_group() as task_group:
            for instrument in idle_instruments:
                if instrument.symbol in trading_symbols:
                    task_group.start_soon(self._update_unless_running, instrument, last_finished_open_time)
                else:
                    task_group.start_soon(self._note_problem, instrument, LoadProblem.NOT_TRADING)

    async def _update_unless_running(self, instrument: Instrument, last_finished_open_time: UtcDateTime) -> None:
        # Another update can have started it while this one asked Binance about the market.
        if instrument.id in self._updating_instrument_ids:
            return

        self._updating_instrument_ids.add(instrument.id)
        try:
            await self._catch_up(instrument, last_finished_open_time)
        except Exception:
            # Whatever went wrong, the other instruments go on, and this one is tried again the next minute.
            log.exception("instrument_update_failed", symbol=instrument.symbol, market=instrument.market)
            await self._note_problem(instrument, LoadProblem.FAILED)
        finally:
            self._updating_instrument_ids.remove(instrument.id)

    async def _catch_up(self, instrument: Instrument, last_finished_open_time: UtcDateTime) -> None:
        """Load what is missing, oldest first, then mark the instrument ready. Stops if it is removed meanwhile."""
        binance_client = self._binance_clients[instrument.market]
        async with self._database_session_factory() as database_session:
            newest_open_time = await read_newest_open_time(database_session, instrument.id)

        next_open_time = last_finished_open_time - FIRST_LOAD_LENGTH if newest_open_time is None else newest_open_time + MINUTE_LENGTH
        loaded_candle_count = 0
        # The end stays the same until it is reached, so no page can hold a candle that is still being built.
        while next_open_time <= last_finished_open_time:
            candles = await binance_client.fetch_candles(instrument.symbol, start=next_open_time, end=last_finished_open_time)
            if not candles:
                break
            if not await self._save_page_while_active(instrument.id, candles):
                return

            newest_open_time = candles[-1].open_time
            next_open_time = newest_open_time + MINUTE_LENGTH
            loaded_candle_count += len(candles)
            if next_open_time > last_finished_open_time and loaded_candle_count >= MAX_CANDLES_PER_PAGE:
                # A long load takes minutes, and more candles finished in that time.
                last_finished_open_time = await binance_client.fetch_last_finished_open_time()
                loaded_candle_count = 0

        if newest_open_time is None:
            # Binance has no prices for it yet.
            return

        async with self._database_session_factory() as database_session:
            await crud.update_instrument_to_ready(database_session, instrument.id)
            await database_session.commit()
        await publish_coins_changed(self._valkey_client)

    async def _save_page_while_active(self, instrument_id: int, candles: Sequence[MinuteCandle]) -> bool:
        """Returns False, without saving, if the instrument was removed."""
        # In a session of its own, so no transaction is open while the next page is on its way.
        async with self._database_session_factory() as database_session:
            if await crud.select_active_instrument(database_session, instrument_id) is None:
                return False

            await save_candles(database_session, instrument_id, candles)
            await crud.update_load_problem(database_session, instrument_id, None)
            await database_session.commit()
        return True

    async def _note_problem(self, instrument: Instrument, load_problem: LoadProblem) -> None:
        try:
            async with self._database_session_factory() as database_session:
                await crud.update_load_problem(database_session, instrument.id, load_problem)
                await database_session.commit()
        except SQLAlchemyError:
            log.exception("load_problem_not_saved", symbol=instrument.symbol, market=instrument.market, load_problem=load_problem)
            return

        await publish_coins_changed(self._valkey_client)


class PriceFeed:
    """Sends the newest minutes of one market's active coins through Valkey, for whoever shows live prices. They are never
    saved: only `CandleWorker` saves.

    With a new connection to Binance every coin starts empty, so an old price is never sent as a new one. And a coin that
    was silent for too long stays so until its next price: the recent minutes we ask for don't show that prices arrive.
    """

    def __init__(
        self, market: Market, database_session_factory: DatabaseSessionFactory, binance_client: BinanceClient, valkey_client: Redis
    ) -> None:
        self._market = market
        self._database_session_factory = database_session_factory
        self._binance_client = binance_client
        self._valkey_client = valkey_client
        self._active_symbols: frozenset[str] = frozenset()
        self._coins: dict[str, _FollowedCoin] = {}
        # Of the coins from the connection before.
        self._earlier_message_times: dict[str, float] = {}
        self._last_message_at = 0.0
        self._has_news = Event()
        self._failed_tries = 0
        self._lost_at: float | None = None
        self._valkey_lost_at: float | None = None

    async def run(self) -> None:
        """Until it is cancelled. Whatever goes wrong, it connects again."""
        while True:
            retry_after_seconds = 0
            try:
                await self._follow_until_it_breaks()
            except Exception as error:
                first_error = _first_error(error)
                # Only the first failure is logged, or a long outage would fill the log.
                if self._lost_at is None:
                    self._lost_at = current_time()
                    log.warning("price_feed_lost", market=self._market, exc_info=first_error)
                if isinstance(first_error, AppError):
                    retry_after_seconds = first_error.retry_after_seconds or 0

            await sleep(max(_retry_wait_seconds(self._failed_tries), retry_after_seconds))
            self._failed_tries += 1

    async def _follow_until_it_breaks(self) -> None:
        """Ends only by raising."""
        async with open_minute_stream(self._market) as minute_stream:
            self._earlier_message_times |= {coin.symbol: coin.last_message_at for coin in self._coins.values()}
            self._coins = {}
            async with create_task_group() as task_group:
                task_group.start_soon(self._read_prices, minute_stream)
                task_group.start_soon(self._send_prices)
                task_group.start_soon(self._follow_active_coins, minute_stream, task_group)

    async def _read_prices(self, minute_stream: MinuteStream) -> None:
        """Never waits for Valkey, which can take seconds to fail."""
        while True:
            symbol, minute = await minute_stream.read()
            self._last_message_at = current_time()
            coin = self._coins.get(symbol)
            if coin is not None:
                coin.last_message_at = self._last_message_at
                coin.minutes.add([minute])
                self._note_news(coin)

    async def _follow_active_coins(self, minute_stream: MinuteStream, task_group: TaskGroup) -> None:
        """Reads them again every minute: that is how an added coin is found."""
        while True:
            await self._read_active_symbols()
            added_coins = self._update_coins()
            await minute_stream.follow(self._active_symbols)

            # Only now, so no trade can fall between this answer and the first message.
            for coin in added_coins:
                task_group.start_soon(self._load_recent_minutes, coin)
            await sleep(SECONDS_BETWEEN_COIN_READS)

    async def _read_active_symbols(self) -> None:
        """Without Postgres it goes on with the coins it knows."""
        try:
            async with self._database_session_factory() as database_session:
                instruments = await crud.select_active_instruments(database_session)
        except Exception:
            log.exception("feed_coins_not_read", market=self._market)
            return

        self._active_symbols = frozenset(
            instrument.symbol
            for instrument in instruments
            if instrument.market is self._market and instrument.load_problem is not LoadProblem.NOT_TRADING
        )

    def _update_coins(self) -> list[_FollowedCoin]:
        """Returns the added ones."""
        now = current_time()
        if not self._coins:
            self._last_message_at = now

        added_symbols = sorted(self._active_symbols - self._coins.keys())
        added_coins = [
            _FollowedCoin(symbol=symbol, last_message_at=self._earlier_message_times.pop(symbol, now)) for symbol in added_symbols
        ]
        kept_coins = [coin for coin in self._coins.values() if coin.symbol in self._active_symbols]
        self._coins = {coin.symbol: coin for coin in [*kept_coins, *added_coins]}
        return added_coins

    async def _load_recent_minutes(self, coin: _FollowedCoin) -> None:
        """Tries until it works, or the coin is removed. The other coins don't wait for it."""
        failed_tries = 0
        while self._coins.get(coin.symbol) is coin:
            try:
                recent_minutes = await self._binance_client.fetch_recent_minutes(coin.symbol, RECENT_MINUTES)
            except AppError:
                recent_minutes = []

            # A coin that Binance just listed can have none yet, and without any there is no price to send.
            if recent_minutes:
                coin.minutes.add(recent_minutes)
                coin.is_loaded = True
                self._note_news(coin)
                return

            await sleep(_retry_wait_seconds(failed_tries))
            failed_tries += 1

    async def _send_prices(self) -> None:
        while True:
            self._check_silence()
            try:
                await self._send_due_coins()
            except RedisError as error:
                # The minutes stay, and go out as soon as Valkey is back.
                if self._valkey_lost_at is None:
                    self._valkey_lost_at = current_time()
                    log.warning("prices_not_sent", market=self._market, exc_info=error)
                await sleep(VALKEY_RETRY_SECONDS)
                continue

            with move_on_after(SECONDS_BETWEEN_QUIET_COIN_CHECKS):
                await self._has_news.wait()
            self._has_news = Event()

    async def _send_due_coins(self) -> None:
        for coin in list(self._coins.values()):
            now = current_time()
            if not coin.should_be_sent(now):
                continue

            # Before sending, so a price that arrives meanwhile counts as news.
            coin.has_news = False
            coin.sent_at = now
            await publish(self._valkey_client, channel_name(self._market, coin.symbol), coin.minutes.to_message())
            self._note_sent()

    def _check_silence(self) -> None:
        """A connection can stay open, and answer pings, without sending a single price."""
        if self._coins and current_time() - self._last_message_at > MAX_FEED_SILENCE_SECONDS:
            raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE)

    def _note_news(self, coin: _FollowedCoin) -> None:
        coin.has_news = True
        self._has_news.set()

    def _note_sent(self) -> None:
        self._failed_tries = 0
        if self._valkey_lost_at is not None:
            log.info("prices_sent_again", market=self._market, lost_seconds=round(current_time() - self._valkey_lost_at))
            self._valkey_lost_at = None
        if self._lost_at is not None:
            log.info("price_feed_works_again", market=self._market, lost_seconds=round(current_time() - self._lost_at))
            self._lost_at = None


@dataclass(kw_only=True)
class _FollowedCoin:
    symbol: str
    last_message_at: float
    minutes: RecentMinutes = field(default_factory=RecentMinutes)
    # Until then its older minutes are missing, which a chart would show as a hole.
    is_loaded: bool = False
    has_news: bool = False
    sent_at: float = 0.0

    def should_be_sent(self, now: float) -> bool:
        is_silent = now - self.last_message_at > MAX_COIN_SILENCE_SECONDS
        is_due = self.has_news or now - self.sent_at >= QUIET_COIN_SECONDS
        return self.is_loaded and not is_silent and is_due


def _first_error(error: BaseException) -> BaseException:
    """A task group wraps what its tasks raise, also when it is only one."""
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


def _retry_wait_seconds(failed_tries: int) -> int:
    return FEED_RETRY_WAITS_SECONDS[min(failed_tries, len(FEED_RETRY_WAITS_SECONDS) - 1)]


def _seconds_until_next_update(now: UtcDateTime) -> float:
    """At 14:20:45 that is 17 seconds: until 14:21:02."""
    return 60 - now.second - now.microsecond / 1_000_000 + UPDATE_DELAY_SECONDS
