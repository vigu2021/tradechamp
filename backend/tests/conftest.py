import logging
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Annotated

import anyio
import httpx2
import pytest
from alembic import command
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import LogFormat, Settings
from app.core.db import DatabaseEngine, create_database_engine
from app.core.errors.codes import AppError, CoreError
from app.core.logging import configure_logging
from app.core.valkey import ValkeyClient
from app.main import build_api, wrap_with_tracing_and_cors
from tests.helpers import FAKE_CRASH_MESSAGE, OpenClient, alembic_config_for_test_database, make_test_settings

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
    return make_test_settings()


@pytest.fixture(scope="session")
def migrated_test_database_url() -> SecretStr:
    """The test database's URL, after bringing it to the latest migration (once per test run)."""
    command.upgrade(alembic_config_for_test_database(), "head")
    return make_test_settings().database_url


@pytest.fixture
async def database_engine(migrated_test_database_url: SecretStr) -> AsyncIterator[AsyncEngine]:
    """An engine for the migrated test database. Anything committed through it stays: tests clean up after themselves."""
    test_database_engine = create_database_engine(migrated_test_database_url)
    yield test_database_engine
    await test_database_engine.dispose()


@pytest.fixture
async def database_session(database_engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A session inside a transaction that is rolled back after the test, so tests never see each other's rows.

    A commit inside the test only releases a savepoint, so it is rolled back too.
    """
    async with database_engine.connect() as connection:
        test_transaction = await connection.begin()
        async with AsyncSession(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
            yield session
        await test_transaction.rollback()


@pytest.fixture
def api(settings: Settings) -> FastAPI:
    api = build_api(settings)
    _add_test_routes(api)
    return api


@pytest.fixture
async def client(api: FastAPI, settings: Settings) -> AsyncIterator[httpx2.AsyncClient]:
    async with _client_for(api, settings) as test_client:
        yield test_client


@pytest.fixture
async def open_client_with(settings: Settings) -> AsyncIterator[OpenClient]:
    """Open clients for apps with some settings replaced, such as an unreachable store.

    Every client it opens is closed, with its app's stores, after the test.
    """
    async with AsyncExitStack() as exit_stack:

        async def open_client(**setting_overrides: SecretStr) -> httpx2.AsyncClient:
            changed_settings = settings.model_copy(update=setting_overrides)
            api = build_api(changed_settings)
            _add_test_routes(api)
            return await exit_stack.enter_async_context(_client_for(api, changed_settings))

        yield open_client


@asynccontextmanager
async def _client_for(api: FastAPI, settings: Settings) -> AsyncGenerator[httpx2.AsyncClient]:
    """A client for the full production stack, inside the app's real startup and shutdown.

    The test transport doesn't run them itself, so the client is opened inside the app's lifespan.
    """
    transport = httpx2.ASGITransport(app=wrap_with_tracing_and_cors(api, settings))
    async with api.router.lifespan_context(api), httpx2.AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client


def _add_test_routes(api: FastAPI) -> None:
    """Test-only routes, under `/_test`."""
    _add_error_routes(api)
    _add_store_routes(api)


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

    @api.get("/_test/valkey")
    async def valkey_ping(valkey_client: ValkeyClient) -> dict[str, bool]:
        return {"pong": await valkey_client.ping()}


def _add_error_routes(api: FastAPI) -> None:
    """Routes that trigger each kind of error."""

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
