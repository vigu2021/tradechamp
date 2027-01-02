"""Binance's websocket: every change of the current 1-minute candle, for many coins at once."""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Final

from anyio import Event, fail_after
from pydantic import ValidationError
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import InvalidStatus, WebSocketException

from app.core.errors.codes import AppError
from app.instruments.binance.answers import StreamConfirmation, StreamedCandle, StreamMessage
from app.instruments.binance.client import SLOW_DOWN_STATUSES, from_milliseconds, requested_wait_seconds
from app.instruments.errors import InstrumentError
from app.instruments.models import Market
from app.instruments.types import LiveMinute

# Without `/market` Binance confirms everything, but never sends a candle.
STREAM_URLS: Final[dict[Market, str]] = {Market.PERP: "wss://fstream.binance.com/market/ws"}
CONNECT_TIMEOUT_SECONDS: Final = 10
CONFIRMATION_TIMEOUT_SECONDS: Final = 10
PING_SECONDS: Final = 5
CLOSE_TIMEOUT_SECONDS: Final = 1


@asynccontextmanager
async def open_minute_stream(market: Market) -> AsyncGenerator[MinuteStream]:
    """Raises `AppError(InstrumentError.EXCHANGE_UNAVAILABLE)`, with the time to wait if Binance told us to slow down."""
    try:
        connection = await connect(
            STREAM_URLS[market],
            open_timeout=CONNECT_TIMEOUT_SECONDS,
            ping_interval=PING_SECONDS,
            ping_timeout=PING_SECONDS,
            close_timeout=CLOSE_TIMEOUT_SECONDS,
        )
    except (WebSocketException, OSError) as error:
        raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE, retry_after_seconds=_slow_down_seconds(error)) from error

    async with connection:
        yield MinuteStream(connection)


class MinuteStream:
    """One connection, for up to 1024 coins. It starts without any.

    Both methods raise `AppError(InstrumentError.EXCHANGE_UNAVAILABLE)` once it is broken: open a new one then.
    """

    def __init__(self, connection: ClientConnection) -> None:
        self._connection = connection
        self._followed_symbols: frozenset[str] = frozenset()
        self._confirmations: dict[int, Event] = {}
        self._last_request_id = 0

    async def follow(self, symbols: frozenset[str]) -> None:
        """Follows exactly these from now on, and returns once Binance confirmed it. `read` must run meanwhile, since the
        confirmation comes between the candles."""
        # First, or swapping one of 1024 coins would be one too many for a moment.
        await self._request("UNSUBSCRIBE", self._followed_symbols - symbols)
        await self._request("SUBSCRIBE", symbols - self._followed_symbols)
        self._followed_symbols = symbols

    async def read(self) -> tuple[str, LiveMinute]:
        """The next change, with the coin's symbol. Only one task may call it."""
        while True:
            try:
                text = await self._connection.recv()
                message = StreamMessage.validate_json(text)
            except (WebSocketException, ValidationError) as error:
                raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE) from error

            if isinstance(message, StreamConfirmation):
                self._confirmations.pop(message.id).set()
            else:
                return message.symbol, _to_live_minute(message)

    async def _request(self, method: str, symbols: frozenset[str]) -> None:
        if not symbols:
            return

        self._last_request_id += 1
        confirmation = self._confirmations[self._last_request_id] = Event()
        stream_names = [f"{symbol.lower()}@kline_1m" for symbol in sorted(symbols)]
        try:
            await self._connection.send(json.dumps({"method": method, "params": stream_names, "id": self._last_request_id}))
            with fail_after(CONFIRMATION_TIMEOUT_SECONDS):
                await confirmation.wait()
        except (WebSocketException, TimeoutError) as error:
            raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE) from error


def _slow_down_seconds(error: Exception) -> int | None:
    if not isinstance(error, InvalidStatus) or error.response.status_code not in SLOW_DOWN_STATUSES:
        return None
    return requested_wait_seconds(error.response.headers.get("Retry-After"))


def _to_live_minute(streamed_candle: StreamedCandle) -> LiveMinute:
    candle = streamed_candle.candle
    return LiveMinute(
        open_time=from_milliseconds(candle.open_time_milliseconds),
        open=Decimal(candle.open),
        high=Decimal(candle.high),
        low=Decimal(candle.low),
        close=Decimal(candle.close),
        volume=Decimal(candle.volume),
        trade_count=candle.trade_count,
    )
