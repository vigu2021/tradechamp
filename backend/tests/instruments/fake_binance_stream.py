"""A stand-in for Binance's websocket: a real one on this machine, whose messages look like those recorded on 2027-01-02."""

import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from app.core.time import UtcDateTime
from tests.support.fake_binance import milliseconds


@dataclass
class FakeBinanceStream:
    """`refusals` are given to the next connections instead of accepting them, in order, until none is left."""

    url: str = ""
    requests: list[dict[str, Any]] = field(default_factory=list)
    refusals: list[tuple[HTTPStatus, dict[str, str]]] = field(default_factory=list)
    is_confirming: bool = True
    connection_count: int = 0
    _connection: ServerConnection | None = None

    async def send_text(self, text: str) -> None:
        assert self._connection is not None
        await self._connection.send(text)

    async def send_minute(self, symbol: str, open_time: UtcDateTime, *, trade_count: int = 10, close: str = "27000.00") -> None:
        await self.send_text(minute_message(symbol, open_time, trade_count=trade_count, close=close))

    async def cut_connection(self) -> None:
        assert self._connection is not None
        await self._connection.close()

    def refuse_next(self, connection: ServerConnection, _request: Request) -> Response | None:
        if not self.refusals:
            return None
        status, headers = self.refusals.pop(0)
        response = connection.respond(status, "")
        response.headers.update(headers)
        return response

    async def answer_requests(self, connection: ServerConnection) -> None:
        self._connection = connection
        self.connection_count += 1
        try:
            async for text in connection:
                request = json.loads(text)
                self.requests.append(request)
                if self.is_confirming:
                    await connection.send(json.dumps({"result": None, "id": request["id"]}))
        except ConnectionClosed:
            return


@asynccontextmanager
async def run_fake_binance_stream() -> AsyncGenerator[FakeBinanceStream]:
    fake_stream = FakeBinanceStream()
    async with serve(fake_stream.answer_requests, "127.0.0.1", 0, process_request=fake_stream.refuse_next) as server:
        port = next(iter(server.sockets)).getsockname()[1]
        fake_stream.url = f"ws://127.0.0.1:{port}"
        yield fake_stream


def minute_message(symbol: str, open_time: UtcDateTime, *, trade_count: int = 10, close: str = "27000.00", interval: str = "1m") -> str:
    opens_at = milliseconds(open_time)
    candle = {
        "t": opens_at,
        "T": opens_at + 59_999,
        "s": symbol,
        "i": interval,
        "f": 8622416444,
        "L": 8622418521,
        "o": "26990.00",
        "c": close,
        "h": "27100.00",
        "l": "26900.00",
        "v": "73.746",
        "n": trade_count,
        "x": False,
        "q": "3463032.11830",
        "V": "45.230",
        "Q": "2123844.59440",
        "B": "0",
    }
    return json.dumps({"e": "kline", "E": opens_at + 23_349, "s": symbol, "k": candle})
