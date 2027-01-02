from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from types import TracebackType
from typing import override

import anyio
import httpx2
import pytest
from alembic import command
from fastapi import FastAPI
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from app.core.channel_listener import ChannelListener
from app.core.config import LogFormat, Settings
from app.core.db import create_database_engine
from app.core.logging import configure_logging
from app.core.valkey import create_valkey_client
from app.instruments.models import Instrument, Market
from app.main import build_api, wrap_with_tracing
from tests.support.api_test_routes import add_test_routes
from tests.support.channels import run_channel_listener
from tests.support.helpers import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    OpenClient,
    alembic_config_for_test_database,
    make_test_settings,
    refuse_a_valkey_that_saves_to_disk,
    sign_up,
)
from tests.support.instruments import add_usdt_instrument


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def text_logging() -> None:
    """Point logging at the current stderr before each test, in the default format."""
    configure_logging(LogFormat.TEXT, "INFO")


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
def database_session_factory(database_connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """For code that opens its own short sessions: they join the test's transaction, like `database_session`."""
    return _session_factory_joining(database_connection)


@pytest.fixture
async def instrument(database_session: AsyncSession) -> Instrument:
    return await add_usdt_instrument(database_session, "BTC", Market.PERP)


@pytest.fixture
async def valkey_client(settings: Settings) -> AsyncIterator[Redis]:
    """The test Valkey, emptied before the test.

    Raises `RuntimeError` instead of emptying a Valkey that saves to disk: only the memory-only valkey-test may be wiped.
    """
    test_valkey_client = create_valkey_client(settings.valkey_url)
    try:
        await refuse_a_valkey_that_saves_to_disk(test_valkey_client)
        await test_valkey_client.flushdb()
        yield test_valkey_client
    finally:
        await test_valkey_client.aclose()


@pytest.fixture
def turn_taking_session_factory(database_connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """For code that opens several sessions at once: a test's sessions share one connection, so each waits until the one
    before it is closed."""
    turn_lock = anyio.Lock()

    class TurnTakingSession(AsyncSession):
        @override
        async def __aenter__(self) -> AsyncSession:
            await turn_lock.acquire()
            return await super().__aenter__()

        @override
        async def __aexit__(self, type_: type[BaseException] | None, value: BaseException | None, traceback: TracebackType | None) -> None:
            try:
                await super().__aexit__(type_, value, traceback)
            finally:
                turn_lock.release()

    return async_sessionmaker(
        bind=database_connection, class_=TurnTakingSession, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest.fixture
async def channel_listener(valkey_client: Redis) -> AsyncIterator[ChannelListener]:
    """One of the test's own, already subscribed. The app of `client` runs another one."""
    async with run_channel_listener(valkey_client) as listener:
        yield listener


@pytest.fixture
def api(settings: Settings) -> FastAPI:
    api = build_api(settings)
    add_test_routes(api)
    return api


@pytest.fixture
async def client(api: FastAPI, database_connection: AsyncConnection, valkey_client: Redis) -> AsyncIterator[httpx2.AsyncClient]:
    """A client for the full app, using the test's stores: its database sessions join the test's rolled-back
    transaction, and it talks to the test Valkey."""
    async with _client_for(api) as test_client:
        api.state.database_session_factory = _session_factory_joining(database_connection)
        api.state.valkey_client = valkey_client
        yield test_client


@pytest.fixture
async def logged_in_client(client: httpx2.AsyncClient) -> httpx2.AsyncClient:
    """`client`, logged in as a viewer."""
    response = await sign_up(client, FAKE_EMAIL, FAKE_PASSWORD)
    response.raise_for_status()
    return client


@pytest.fixture
async def open_client_with(settings: Settings) -> AsyncIterator[OpenClient]:
    """Open clients for apps with some settings replaced, such as an unreachable store.

    Every client it opens is closed, with its app's stores, after the test.
    """
    async with AsyncExitStack() as exit_stack:

        async def open_client(**setting_overrides: object) -> httpx2.AsyncClient:
            changed_settings = settings.model_copy(update=setting_overrides)
            api = build_api(changed_settings)
            add_test_routes(api)
            return await exit_stack.enter_async_context(_client_for(api))

        yield open_client


@asynccontextmanager
async def _client_for(api: FastAPI) -> AsyncGenerator[httpx2.AsyncClient]:
    """A client for the full production stack, inside the app's real startup and shutdown.

    The test transport doesn't run them itself, so the client is opened inside the app's lifespan.
    """
    transport = httpx2.ASGITransport(app=wrap_with_tracing(api))
    async with api.router.lifespan_context(api), httpx2.AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client


def _session_factory_joining(database_connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """Sessions inside the connection's transaction: their commits and rollbacks only touch savepoints."""
    return async_sessionmaker(bind=database_connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
