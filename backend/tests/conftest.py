import logging
from collections.abc import AsyncIterator
from typing import Annotated

import anyio
import httpx2
import pytest
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app.core.config import LogFormat, Settings
from app.core.errors import AppError, CoreError
from app.core.logging import configure_logging
from app.main import build_api, wrap_with_tracing_and_cors
from tests.helpers import FAKE_CRASH_MESSAGE, WEB_ORIGIN

TEAPOT_STATUS = 418


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def text_logging() -> None:
    """Point logging at the current stderr before each test, in the default format.

    The test client's own request lines are silenced: they show the URLs tests send, not server logs.
    """
    configure_logging(LogFormat.TEXT, "INFO")
    logging.getLogger("httpx2").setLevel(logging.WARNING)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, web_origin=WEB_ORIGIN)


@pytest.fixture
def api(settings: Settings) -> FastAPI:
    api = build_api(settings)
    _add_test_routes(api)
    return api


@pytest.fixture
async def client(api: FastAPI, settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app=wrap_with_tracing_and_cors(api, settings))
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://test"
    ) as test_client:
        yield test_client


def _add_test_routes(api: FastAPI) -> None:
    """Routes that trigger each kind of error, under `/_test`."""

    @api.get("/_test/app-error")
    async def app_error() -> None:
        raise AppError(CoreError.NOT_FOUND)

    @api.get("/_test/crash")
    async def crash() -> None:
        """Waits briefly before crashing, so concurrent test requests really overlap."""
        await anyio.sleep(0.01)
        raise RuntimeError(FAKE_CRASH_MESSAGE)

    @api.get("/_test/crash-mid-stream")
    async def crash_mid_stream() -> StreamingResponse:
        """Starts a 200 response, then crashes halfway through the body."""

        async def body_chunks() -> AsyncIterator[bytes]:
            yield b"partial"
            raise RuntimeError(FAKE_CRASH_MESSAGE)

        return StreamingResponse(body_chunks())

    @api.get("/_test/teapot")
    async def teapot() -> None:
        raise HTTPException(
            TEAPOT_STATUS, detail=FAKE_CRASH_MESSAGE, headers={"Retry-After": "5"}
        )

    @api.post("/_test/echo")
    async def echo(credentials: _Credentials) -> dict[str, bool]:
        return {"ok": bool(credentials.email)}

    @api.post("/_test/order")
    async def order(order: _Order) -> dict[str, int]:
        return {"item_count": len(order.items)}

    @api.get("/_test/page")
    async def page(limit: Annotated[int, Query(le=100)]) -> dict[str, int]:
        return {"limit": limit}


class _Credentials(BaseModel):
    email: str
    password: str = Field(min_length=12)

    @field_validator("email")
    @classmethod
    def email_must_contain_at_sign(cls, email: str) -> str:
        """A custom validator whose message quotes the input, as careless ones do."""
        if "@" not in email:
            message = f"not an email: {email}"
            raise ValueError(message)
        return email


class _Order(BaseModel):
    items: list[_OrderItem]


class _OrderItem(BaseModel):
    quantity: int = Field(gt=0)
