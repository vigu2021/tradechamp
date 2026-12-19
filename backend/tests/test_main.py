from collections.abc import Iterator

import httpx2
import pytest
from fastapi import FastAPI
from starlette.types import Message

from app.core.config import Settings
from app.main import MAX_REQUEST_BODY_BYTES, wrap_with_tracing_and_cors
from tests.helpers import ORIGIN_HEADERS

pytestmark = pytest.mark.anyio


async def test_startup_and_shutdown_pass_through_every_layer(api: FastAPI, settings: Settings) -> None:
    lifespan_events: Iterator[Message] = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])
    sent_event_types: list[str] = []

    async def receive() -> Message:
        return next(lifespan_events)

    async def send(message: Message) -> None:
        sent_event_types.append(message["type"])

    app = wrap_with_tracing_and_cors(api, settings)
    await app({"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}}, receive, send)

    assert sent_event_types == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


async def test_a_body_over_the_limit_is_refused_before_it_is_parsed(client: httpx2.AsyncClient) -> None:
    oversized_body = b'{"email": "' + b"x" * MAX_REQUEST_BODY_BYTES + b'"}'

    response = await client.post("/auth/signup", content=oversized_body, headers={**ORIGIN_HEADERS, "Content-Type": "application/json"})

    assert response.status_code == 413
    assert "X-Request-ID" in response.headers
