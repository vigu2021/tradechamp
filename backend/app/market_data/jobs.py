"""Long work on candles that runs on its own, not inside a request. A job opens and commits its own short sessions."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx2
import structlog
from anyio import Lock, create_task_group, sleep
from anyio.abc import TaskGroup
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import DatabaseSessionFactory
from app.core.time import UtcDateTime, to_utc
from app.market_data import crud, worker_signals
from app.market_data.binance.client import MAX_CANDLES_PER_PAGE, BinanceClient
from app.market_data.models import Instrument, LoadProblem, Market
from app.market_data.service import save_candles
from app.market_data.types import MINUTE_LENGTH, MinuteCandle

FIRST_LOAD_LENGTH: Final = timedelta(days=5 * 365)
# After the minute starts, so a clock that runs a little fast doesn't make every update a minute late.
UPDATE_DELAY_SECONDS: Final = 2
VALKEY_RETRY_SECONDS: Final = 5

log = structlog.get_logger()


class CandleWorker:
    """Keeps the candles of every active instrument up to date.

    The saved candles of an instrument always stay one unbroken stretch, so this can be stopped at any moment, and the
    next update continues from the newest one. Anything else that saves candles has to keep it unbroken too, or the hole
    stays hidden.

    `waiting_valkey_client` waits up to `worker_signals.MAX_WAIT_SECONDS` for an answer, so its read timeout has to be longer.
    """

    def __init__(
        self,
        database_session_factory: DatabaseSessionFactory,
        http_client: httpx2.AsyncClient,
        valkey_client: Redis,
        waiting_valkey_client: Redis,
    ) -> None:
        self._database_session_factory = database_session_factory
        self._valkey_client = valkey_client
        self._waiting_valkey_client = waiting_valkey_client
        self._binance_clients = {market: BinanceClient(http_client, market) for market in Market}
        # Instruments that aren't ready load one after another, so the first can be used long before the last.
        self._first_load_locks = {market: Lock() for market in Market}
        self._updating_instrument_ids: set[int] = set()

    async def run(self) -> None:
        """Runs until it is cancelled."""
        async with create_task_group() as task_group:
            task_group.start_soon(self._update_every_minute, task_group)
            task_group.start_soon(self._update_when_added, task_group)

    async def update_all_instruments(self) -> None:
        async with self._database_session_factory() as database_session:
            instruments = await crud.select_active_instruments(database_session)

        async with create_task_group() as task_group:
            for market in Market:
                market_instruments = [instrument for instrument in instruments if instrument.market is market]
                task_group.start_soon(self._update_market, market, market_instruments)

    async def update_instrument(self, instrument_id: int) -> None:
        """Does nothing for an instrument that was removed again."""
        async with self._database_session_factory() as database_session:
            instrument = await crud.select_active_instrument(database_session, instrument_id)

        if instrument is not None:
            await self._update_market(instrument.market, [instrument])

    async def _update_every_minute(self, task_group: TaskGroup) -> None:
        while True:
            # Not waited for, since a first load takes many minutes.
            task_group.start_soon(_log_failure, self.update_all_instruments)
            try:
                await worker_signals.renew_heartbeat(self._valkey_client)
            except RedisError:
                log.exception("heartbeat_not_renewed")

            await sleep(_seconds_until_next_update(to_utc(datetime.now(UTC))))

    async def _update_when_added(self, task_group: TaskGroup) -> None:
        while True:
            try:
                instrument_id = await worker_signals.wait_for_added_instrument(self._waiting_valkey_client)
            except RedisError:
                log.exception("added_instruments_unreadable")
                await sleep(VALKEY_RETRY_SECONDS)
                continue

            if instrument_id is not None:
                task_group.start_soon(_log_failure, self.update_instrument, instrument_id)

    async def _update_market(self, market: Market, instruments: Sequence[Instrument]) -> None:
        """Every instrument is on this market. One that is still being updated is left to that update."""
        idle_instruments = [instrument for instrument in instruments if instrument.id not in self._updating_instrument_ids]
        if not idle_instruments:
            return

        try:
            trading_pairs = await self._binance_clients[market].fetch_trading_pairs()
            last_finished_open_time = await self._binance_clients[market].fetch_last_finished_open_time()
        except Exception:
            log.exception("market_update_failed", market=market)
            for instrument in idle_instruments:
                await self._note_problem(instrument, LoadProblem.FAILED)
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
            await self._update(instrument, last_finished_open_time)
        except Exception:
            # Whatever went wrong, the other instruments go on, and this one is tried again the next minute.
            log.exception("instrument_update_failed", symbol=instrument.symbol, market=instrument.market)
            await self._note_problem(instrument, LoadProblem.FAILED)
        finally:
            self._updating_instrument_ids.remove(instrument.id)

    async def _update(self, instrument: Instrument, last_finished_open_time: UtcDateTime) -> None:
        if instrument.is_ready:
            await self._catch_up(instrument, last_finished_open_time)
            return

        async with self._first_load_locks[instrument.market]:
            # It may have waited for hours.
            last_finished_open_time = await self._binance_clients[instrument.market].fetch_last_finished_open_time()
            await self._catch_up(instrument, last_finished_open_time)

    async def _catch_up(self, instrument: Instrument, last_finished_open_time: UtcDateTime) -> None:
        """Load until nothing is missing any more, then mark the instrument ready. Stops if it is removed meanwhile."""
        candles_are_missing = True
        while candles_are_missing:
            saved_candle_count = await self._load_missing_candles(instrument, last_finished_open_time)
            if saved_candle_count is None:
                return

            # A long load takes minutes, and more candles finished in that time.
            candles_are_missing = saved_candle_count >= MAX_CANDLES_PER_PAGE
            if candles_are_missing:
                last_finished_open_time = await self._binance_clients[instrument.market].fetch_last_finished_open_time()

        async with self._database_session_factory() as database_session:
            await crud.update_instrument_to_ready(database_session, instrument.id)
            await database_session.commit()

    async def _load_missing_candles(self, instrument: Instrument, last_finished_open_time: UtcDateTime) -> int | None:
        """Load from the newest saved candle up to `last_finished_open_time`, oldest first. Returns how many were saved, or
        None if the instrument was removed meanwhile."""
        async with self._database_session_factory() as database_session:
            newest_open_time = await crud.select_newest_open_time(database_session, instrument.id)

        next_open_time = last_finished_open_time - FIRST_LOAD_LENGTH if newest_open_time is None else newest_open_time + MINUTE_LENGTH
        saved_candle_count = 0

        # The end stays the same for every page, so no page can hold a candle that is still being built.
        while next_open_time <= last_finished_open_time:
            candles = await self._binance_clients[instrument.market].fetch_candles(
                instrument.symbol, start=next_open_time, end=last_finished_open_time
            )
            if not candles:
                break

            if not await self._save_page_while_active(instrument.id, candles):
                return None
            saved_candle_count += len(candles)
            next_open_time = candles[-1].open_time + MINUTE_LENGTH

        return saved_candle_count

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


async def _log_failure[*Arguments](update: Callable[[*Arguments], Awaitable[None]], *arguments: *Arguments) -> None:
    """For an update that couldn't even start, such as with Postgres down: the worker goes on, and tries again the next minute."""
    try:
        await update(*arguments)
    except Exception:
        log.exception("update_failed")


def _seconds_until_next_update(now: UtcDateTime) -> float:
    """At 14:20:45 that is 17 seconds: until 14:21:02."""
    return 60 - now.second - now.microsecond / 1_000_000 + UPDATE_DELAY_SECONDS
