"""Routes only the tests have, to trigger errors and outages on demand."""

from collections.abc import AsyncIterator
from typing import Annotated, Final

import anyio
from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.auth.dependencies import get_current_user
from app.core.db import DatabaseEngine, DatabaseSession
from app.core.errors.codes import AppError, CoreError
from app.core.valkey import ValkeyClient
from tests.support.helpers import FAKE_CRASH_MESSAGE

TEAPOT_STATUS: Final = 418
POOL_WAIT_SECONDS: Final = 0.05


def add_test_routes(api: FastAPI) -> None:
    _add_error_routes(api)
    _add_store_routes(api)
    _add_websocket_route(api)


def _add_store_routes(api: FastAPI) -> None:
    """Routes that use Postgres or Valkey, to test what happens when one is unreachable or a query fails."""

    @api.get("/_test/postgres")
    async def postgres_query(database_engine: DatabaseEngine) -> dict[str, int]:
        async with database_engine.connect() as connection:
            selected = await connection.execute(text("SELECT 1"))
            return {"value": selected.scalar_one()}

    @api.get("/_test/postgres-cancelled-query")
    async def postgres_cancelled_query(database_engine: DatabaseEngine) -> None:
        async with database_engine.connect() as connection:
            await connection.execute(text("SET LOCAL statement_timeout = 1"))
            await connection.execute(text("SELECT pg_sleep(1)"))

    @api.get("/_test/postgres-division-by-zero")
    async def postgres_division_by_zero(database_engine: DatabaseEngine) -> None:
        async with database_engine.connect() as connection:
            await connection.execute(text("SELECT 1 / 0"))

    @api.get("/_test/postgres-pool-exhausted")
    async def postgres_pool_exhausted(database_engine: DatabaseEngine) -> None:
        """Ask a one-connection pool for a second connection while holding the first: the pool's real TimeoutError."""
        single_connection_engine = create_async_engine(database_engine.url, pool_size=1, max_overflow=0, pool_timeout=POOL_WAIT_SECONDS)
        try:
            async with single_connection_engine.connect(), single_connection_engine.connect():
                pass
        finally:
            await single_connection_engine.dispose()

    @api.get("/_test/logged-in-transaction", dependencies=[Depends(get_current_user)])
    async def logged_in_transaction(database_session: DatabaseSession) -> dict[str, bool]:
        """Whether the route's own session has a transaction open once the login check has run (it shouldn't)."""
        return {"in_transaction": database_session.in_transaction()}

    @api.get("/_test/valkey")
    async def valkey_ping(valkey_client: ValkeyClient) -> dict[str, bool]:
        return {"pong": await valkey_client.ping()}


def _add_error_routes(api: FastAPI) -> None:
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
        raise HTTPException(TEAPOT_STATUS, detail=FAKE_CRASH_MESSAGE, headers={"Retry-After": "5"})

    @api.post("/_test/echo")
    async def echo(credentials: _Credentials) -> dict[str, bool]:
        return {"ok": bool(credentials.email)}

    @api.post("/_test/order")
    async def order(order: _Order) -> dict[str, int]:
        return {"item_count": len(order.items)}

    @api.get("/_test/page")
    async def page(limit: Annotated[int, Query(le=100)]) -> dict[str, int]:
        return {"limit": limit}


def _add_websocket_route(api: FastAPI) -> None:
    @api.websocket("/_test/websocket")
    async def say_hello(websocket: WebSocket) -> None:
        """Needs no login."""
        await websocket.accept()
        await websocket.send_text("hello")
        await websocket.receive()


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
