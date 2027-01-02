"""What the chart page reads, and what it is told while it is open."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Final

import anyio
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.service import read_candles
from app.candles.types import Timeframe, TimeframeCandle
from app.chart.types import CoinListUpdated, LiveEvent, PriceFeedStopped, PriceUpdated, StillConnected
from app.core.channel_listener import ChannelWatch
from app.core.time import UtcDateTime
from app.instruments.service import live_price_channel, read_live_minutes, read_ready_instrument
from app.instruments.types import COINS_CHANGED_CHANNEL, InstrumentSummary

# The worker saves its coins shortly after each other, so this makes one list of several changes.
COIN_LIST_DELAY_SECONDS: Final = 1
# The browser takes 5 seconds of silence for a broken connection.
MAX_SILENCE_SECONDS: Final = 3
# The feed sends a price at least about once a second, also of a quiet coin.
MAX_PRICE_SILENCE_SECONDS: Final = 5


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
        self._instruments: dict[int, InstrumentSummary] = {}
        self._followed_price: _FollowedPrice | None = None
        self._coin_list_due_at: float | None = current_time()
        self._last_event_at = current_time()
        self._set_channels()

    def follow_price(self, instrument_id: int | None) -> None:
        """One coin at a time: the one before is forgotten. None follows no coin."""
        self._followed_price = (
            None if instrument_id is None else _FollowedPrice(instrument_id=instrument_id, last_price_at=self._current_time())
        )
        self._set_channels()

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
        """The coin list goes first, since it decides which coins can have prices."""
        now = self._current_time()
        if self._coin_list_due_at is not None and now >= self._coin_list_due_at:
            return await self._update_coin_list()

        price_event = self._find_price_event(now)
        if price_event is not None:
            return price_event

        if now >= self._last_event_at + MAX_SILENCE_SECONDS:
            return StillConnected()
        return None

    async def _update_coin_list(self) -> CoinListUpdated:
        # Before reading, so `send_coin_list_again` during the read leads to another list.
        self._coin_list_due_at = None
        instruments = await self._read_coin_list()
        self._instruments = {instrument.id: instrument for instrument in instruments}
        self._set_channels()
        return CoinListUpdated(instruments)

    def _find_price_event(self, now: float) -> PriceUpdated | PriceFeedStopped | None:
        followed_price = self._followed_price
        if followed_price is None:
            return None

        if followed_price.newest_message is not None:
            candles = read_live_minutes(followed_price.newest_message)
            followed_price.newest_message = None
            return PriceUpdated(followed_price.instrument_id, candles)

        if not followed_price.is_stopped and now >= followed_price.stops_at():
            followed_price.is_stopped = True
            return PriceFeedStopped(followed_price.instrument_id)
        return None

    async def _wait_for_news(self) -> None:
        wait_until = self._last_event_at + MAX_SILENCE_SECONDS
        if self._coin_list_due_at is not None:
            wait_until = min(wait_until, self._coin_list_due_at)
        if self._followed_price is not None and not self._followed_price.is_stopped:
            wait_until = min(wait_until, self._followed_price.stops_at())

        messages = await self._channel_watch.next_messages(max_wait_seconds=wait_until - self._current_time())
        for channel, text in messages.items():
            if channel != COINS_CHANGED_CHANNEL:
                self._note_price(text)
            elif self._coin_list_due_at is None:
                self._coin_list_due_at = self._current_time() + COIN_LIST_DELAY_SECONDS

    def _note_price(self, text: str) -> None:
        """The watch only hears the coin that is followed now."""
        if self._followed_price is not None:
            self._followed_price.newest_message = text
            self._followed_price.last_price_at = self._current_time()
            self._followed_price.is_stopped = False

    def _set_channels(self) -> None:
        """Needed after a new coin list too: the coin can have been removed, or trade again."""
        channels = {COINS_CHANGED_CHANNEL}
        followed_price = self._followed_price
        if followed_price is not None:
            instrument = self._instruments.get(followed_price.instrument_id)
            if instrument is not None and instrument.is_trading:
                followed_price.can_have_prices = True
                channels.add(live_price_channel(instrument))
            else:
                followed_price.can_have_prices = False
                # One that came together with the new list.
                followed_price.newest_message = None
        self._channel_watch.set_channels(frozenset(channels))


@dataclass(kw_only=True)
class _FollowedPrice:
    """The coin whose prices the browser asked for."""

    instrument_id: int
    last_price_at: float
    newest_message: str | None = None
    # False for a coin that isn't in the list, or no longer trades.
    can_have_prices: bool = False
    is_stopped: bool = False

    def stops_at(self) -> float:
        """When to say that it stopped, if no price comes."""
        return self.last_price_at + MAX_PRICE_SILENCE_SECONDS if self.can_have_prices else self.last_price_at
