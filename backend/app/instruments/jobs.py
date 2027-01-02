"""Long work on candles that runs on its own, not inside a request. A job opens and commits its own short sessions."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx2
import structlog
from anyio import create_task_group, sleep
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.candles.service import read_newest_open_time, save_candles
from app.candles.types import MINUTE_LENGTH, MinuteCandle
from app.core.db import DatabaseSessionFactory
from app.core.time import UtcDateTime, to_utc
from app.instruments import crud, worker_signals
from app.instruments.binance.client import MAX_CANDLES_PER_PAGE, create_binance_clients
from app.instruments.coin_news import publish_coins_changed
from app.instruments.models import Instrument, LoadProblem, Market

FIRST_LOAD_LENGTH: Final = timedelta(days=5 * 365)
# After the minute starts, so a clock that runs a little fast doesn't make every update a minute late.
UPDATE_DELAY_SECONDS: Final = 2

log = structlog.get_logger()


class CandleWorker:
    """Keeps the candles of every active instrument up to date.

    The saved candles of an instrument always stay one unbroken stretch, so this can be stopped at any moment, and the
    next update continues from the newest one. Anything else that saves candles has to keep it unbroken too, or the hole
    stays hidden.
    """

    def __init__(self, database_session_factory: DatabaseSessionFactory, http_client: httpx2.AsyncClient, valkey_client: Redis) -> None:
        self._database_session_factory = database_session_factory
        self._valkey_client = valkey_client
        self._binance_clients = create_binance_clients(http_client)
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


def _seconds_until_next_update(now: UtcDateTime) -> float:
    """At 14:20:45 that is 17 seconds: until 14:21:02."""
    return 60 - now.second - now.microsecond / 1_000_000 + UPDATE_DELAY_SECONDS
