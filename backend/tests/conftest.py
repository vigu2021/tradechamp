import logging
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Final

import anyio
import httpx2
import pytest
from alembic import command
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, SecretStr, field_validator
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.auth.dependencies import AdminUser, get_current_user
from app.core.config import LogFormat, Settings
from app.core.db import DatabaseEngine, DatabaseSession, create_database_engine
from app.core.errors.codes import AppError, CoreError
from app.core.logging import configure_logging
from app.core.valkey import ValkeyClient, create_valkey_client
from app.main import build_api, wrap_with_tracing_and_cors
from tests.helpers import FAKE_CRASH_MESSAGE, OpenClient, alembic_config_for_test_database, make_test_settings

TEAPOT_STATUS: Final = 418
POOL_WAIT_SECONDS: Final = 0.05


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
async def database_connection(database_engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """A connection inside a transaction that is rolled back after the test, so tests never see each other's rows."""
    async with database_engine.connect() as connection:
        test_transaction = await connection.begin()
        yield connection
        await test_transaction.rollback()


@pytest.fixture
async def database_session(database_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """A session in the test's transaction. A commit inside the test only releases a savepoint, so it is rolled back too."""
    async with _session_factory_joining(database_connection)() as session:
        yield session


@pytest.fixture
async def valkey_client(settings: Settings) -> AsyncIterator[Redis]:
    """The test Valkey, emptied before the test.

    Raises `RuntimeError` instead of emptying a Valkey that saves to disk: only the memory-only valkey-test may be wiped.
    """
    test_valkey_client = create_valkey_client(settings.valkey_url)
    try:
        persistence = await test_valkey_client.config_get("appendonly")
        if persistence.get("appendonly") != "no":
            message = "TEST_VALKEY_URL must point at the memory-only valkey-test, which tests empty"
            raise RuntimeError(message)
        await test_valkey_client.flushdb()
        yield test_valkey_client
    finally:
        await test_valkey_client.aclose()


@pytest.fixture
def api(settings: Settings) -> FastAPI:
    api = build_api(settings)
    _add_test_routes(api)
    return api


@pytest.fixture
async def client(
    api: FastAPI, settings: Settings, database_connection: AsyncConnection, valkey_client: Redis
) -> AsyncIterator[httpx2.AsyncClient]:
    """A client for the full app, using the test's stores: its database sessions join the test's rolled-back
    transaction, and it talks to the test Valkey through `valkey_client`, emptied before the test."""
    async with _client_for(api, settings, _TestStores(database_connection, valkey_client)) as test_client:
        yield test_client


@pytest.fixture
async def open_client_with(settings: Settings) -> AsyncIterator[OpenClient]:
    """Open clients for apps with some settings replaced, such as an unreachable store.

    Every client it opens is closed, with its app's stores, after the test.
    """
    async with AsyncExitStack() as exit_stack:

        async def open_client(**setting_overrides: object) -> httpx2.AsyncClient:
            changed_settings = settings.model_copy(update=setting_overrides)
            api = build_api(changed_settings)
            _add_test_routes(api)
            return await exit_stack.enter_async_context(_client_for(api, changed_settings))

        yield open_client


@asynccontextmanager
async def _client_for(api: FastAPI, settings: Settings, test_stores: _TestStores | None = None) -> AsyncGenerator[httpx2.AsyncClient]:
    """A client for the full production stack, inside the app's real startup and shutdown.

    The test transport doesn't run them itself, so the client is opened inside the app's lifespan. Given test
    stores, the app uses them in place of the ones it opened.
    """
    transport = httpx2.ASGITransport(app=wrap_with_tracing_and_cors(api, settings))
    async with api.router.lifespan_context(api), httpx2.AsyncClient(transport=transport, base_url="http://test") as test_client:
        if test_stores is not None:
            api.state.database_session_factory = _session_factory_joining(test_stores.database_connection)
            api.state.valkey_client = test_stores.valkey_client
        yield test_client


@dataclass(frozen=True)
class _TestStores:
    database_connection: AsyncConnection
    valkey_client: Redis


def _session_factory_joining(database_connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """Sessions inside the connection's transaction: their commits and rollbacks only touch savepoints."""
    return async_sessionmaker(bind=database_connection, join_transaction_mode="create_savepoint", expire_on_commit=False)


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

    @api.get("/_test/admin")
    async def admin_only(admin_user: AdminUser) -> dict[str, int]:
        return {"admin_id": admin_user.id}

    @api.get("/_test/logged-in-transaction", dependencies=[Depends(get_current_user)])
    async def logged_in_transaction(database_session: DatabaseSession) -> dict[str, bool]:
        """Whether the route's own session has a transaction open once the login check has run (it shouldn't)."""
        return {"in_transaction": database_session.in_transaction()}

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
