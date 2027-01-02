"""What the chart page reads, and what it is told while it is open."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Final

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.service import read_candles
from app.candles.types import Timeframe, TimeframeCandle
from app.chart.types import CoinListUpdated, LiveEvent, StillConnected
from app.core.channel_listener import ChannelWatch
from app.core.time import UtcDateTime
from app.instruments.service import read_ready_instrument
from app.instruments.types import COINS_CHANGED_CHANNEL, InstrumentSummary

# The worker saves its coins shortly after each other, so this makes one list of several changes.
COIN_LIST_DELAY_SECONDS: Final = 1
# The browser takes 5 seconds of silence for a broken connection.
MAX_SILENCE_SECONDS: Final = 3


async def read_ready_instrument_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: UtcDateTime, max_count: int
) -> list[TimeframeCandle]:
    """`read_candles` for an instrument the chart may show. Raises `AppError(INSTRUMENT_NOT_FOUND)` for any other."""
    instrument = await read_ready_instrument(database_session, instrument_id)
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)


class LiveChart:
    """What one open chart page should be told next."""

    def __init__(
        self,
        channel_watch: ChannelWatch,
        read_coin_list: Callable[[], Awaitable[Sequence[InstrumentSummary]]],
        *,
        current_time: Callable[[], float] = anyio.current_time,
    ) -> None:
        self._channel_watch = channel_watch
        self._read_coin_list = read_coin_list
        self._current_time = current_time
        self._coin_list_due_at: float | None = current_time()
        self._last_event_at = current_time()
        channel_watch.set_channels(frozenset({COINS_CHANGED_CHANNEL}))

    def send_coin_list_again(self) -> None:
        """The backup for news that got lost on its way."""
        self._coin_list_due_at = self._current_time()

    async def next_event(self) -> LiveEvent:
        """Waits for it. Raises the store's own error if Postgres or Valkey is lost."""
        event = await self._find_event()
        while event is None:
            await self._wait_for_news()
            event = await self._find_event()

        self._last_event_at = self._current_time()
        return event

    async def _find_event(self) -> LiveEvent | None:
        now = self._current_time()
        if self._coin_list_due_at is not None and now >= self._coin_list_due_at:
            # Before reading, so a change during the read leads to another list.
            self._coin_list_due_at = None
            return CoinListUpdated(await self._read_coin_list())

        if now >= self._last_event_at + MAX_SILENCE_SECONDS:
            return StillConnected()
        return None

    async def _wait_for_news(self) -> None:
        wait_until = self._last_event_at + MAX_SILENCE_SECONDS
        if self._coin_list_due_at is not None:
            wait_until = min(wait_until, self._coin_list_due_at)

        messages = await self._channel_watch.next_messages(max_wait_seconds=wait_until - self._current_time())
        if COINS_CHANGED_CHANNEL in messages and self._coin_list_due_at is None:
            self._coin_list_due_at = self._current_time() + COIN_LIST_DELAY_SECONDS
