"""A browser's side of a websocket. `httpx2` can't open one, and Starlette's own client runs the app in another thread,
where the test's database connection doesn't work."""

from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import Any, Final

import anyio
import httpx2
from anyio.abc import ObjectSendStream
from anyio.streams.memory import MemoryObjectReceiveStream
from starlette.types import ASGIApp, Message

from tests.support.helpers import ORIGIN_HEADERS

MAX_WAIT_SECONDS: Final = 5


class WebsocketClosedError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"Closed with code {code}")
        self.code = code


class WebsocketConnection:
    """`refusal` is the answer of an app that didn't accept it, else None."""

    def __init__(self, to_app: ObjectSendStream[Message], from_app: MemoryObjectReceiveStream[Message]) -> None:
        self._to_app = to_app
        self._from_app = from_app
        self.refusal: httpx2.Response | None = None

    async def open(self) -> None:
        await self._to_app.send({"type": "websocket.connect"})
        answer = await self._next_message()
        if answer["type"] == "websocket.http.response.start":
            body = await self._next_message()
            self.refusal = httpx2.Response(answer["status"], headers=answer["headers"], content=body["body"])

    async def send_text(self, text: str) -> None:
        await self._to_app.send({"type": "websocket.receive", "text": text})

    async def send_bytes(self, content: bytes) -> None:
        await self._to_app.send({"type": "websocket.receive", "bytes": content})

    async def leave(self) -> None:
        await self._to_app.send({"type": "websocket.disconnect", "code": 1001})

    async def receive_text(self) -> str:
        """Raises `WebsocketClosedError` if the app closed it."""
        message = await self._next_message()
        if message["type"] == "websocket.close":
            raise WebsocketClosedError(message["code"])
        return message["text"]

    def has_message(self) -> bool:
        return self._from_app.statistics().current_buffer_used > 0

    async def _next_message(self) -> Message:
        with anyio.fail_after(MAX_WAIT_SECONDS):
            return await self._from_app.receive()


@asynccontextmanager
async def open_websocket(
    app: ASGIApp, path: str, *, cookies: Mapping[str, str] | None = None, headers: Mapping[str, str] = ORIGIN_HEADERS
) -> AsyncGenerator[WebsocketConnection]:
    """The browser leaves when the `with` block ends, and the app has to finish then."""
    cookie_header = "; ".join(f"{name}={value}" for name, value in (cookies or {}).items())
    all_headers = {"Cookie": cookie_header, **headers} if cookie_header else headers
    scope: dict[str, Any] = {
        "type": "websocket",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "scheme": "ws",
        "query_string": b"",
        "headers": [(name.lower().encode(), value.encode()) for name, value in all_headers.items()],
        "client": ("127.0.0.1", 123),
        "server": ("test", 80),
        "subprotocols": [],
        "extensions": {"websocket.http.response": {}},
    }
    to_app, app_receives = anyio.create_memory_object_stream[Message](100)
    app_sends, from_app = anyio.create_memory_object_stream[Message](100)
    connection = WebsocketConnection(to_app, from_app)

    async def run_app() -> None:
        await app(scope, app_receives.receive, app_sends.send)

    with to_app, app_receives, app_sends, from_app:
        async with anyio.create_task_group() as task_group:
            task_group.start_soon(run_app)
            await connection.open()
            yield connection
            await connection.leave()
            task_group.cancel_scope.deadline = anyio.current_time() + MAX_WAIT_SECONDS
        assert not task_group.cancel_scope.cancelled_caught, "The app didn't notice that the browser left"
