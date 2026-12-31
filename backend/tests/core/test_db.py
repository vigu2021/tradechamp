from contextlib import nullcontext

import anyio
import psycopg.errors
import pytest
import sqlalchemy.exc
from pydantic import SecretStr
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core import db
from app.core.db import create_database_engine, open_database_engine

pytestmark = pytest.mark.anyio


async def test_a_query_blocked_by_a_lock_gives_up_after_the_lock_timeout(database_engine: AsyncEngine) -> None:
    async with database_engine.connect() as locking_connection, database_engine.connect() as blocked_connection:
        await locking_connection.execute(text("LOCK TABLE users IN ACCESS EXCLUSIVE MODE"))

        with anyio.fail_after(4), pytest.raises(sqlalchemy.exc.OperationalError) as raised:
            await blocked_connection.execute(text("SELECT count(*) FROM users"))

    assert isinstance(raised.value.orig, psycopg.errors.LockNotAvailable)


async def test_postgres_ends_an_idle_transaction_and_frees_its_lock(
    database_engine: AsyncEngine, migrated_test_database_url: SecretStr, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db, "QUERY_TIMEOUT_OPTIONS", "-c idle_in_transaction_session_timeout=100")
    short_idle_engine = create_database_engine(migrated_test_database_url)
    try:
        async with short_idle_engine.connect() as idle_connection, database_engine.connect() as waiting_connection:
            await idle_connection.execute(text("LOCK TABLE users IN ACCESS EXCLUSIVE MODE"))

            with anyio.fail_after(4):
                await waiting_connection.execute(text("SELECT count(*) FROM users"))

            with pytest.raises(sqlalchemy.exc.DBAPIError) as raised:
                await idle_connection.execute(text("SELECT 1"))
    finally:
        await short_idle_engine.dispose()

    assert isinstance(raised.value.orig, psycopg.errors.IdleInTransactionSessionTimeout)


async def test_api_connections_have_query_timeouts(migrated_test_database_url: SecretStr) -> None:
    async with open_database_engine(migrated_test_database_url) as api_engine:
        assert await _timeouts(api_engine) == ("5s", "2s", "10s")


async def test_migration_connections_have_no_query_timeouts(migrated_test_database_url: SecretStr) -> None:
    async with open_database_engine(migrated_test_database_url, with_query_timeouts=False) as migration_engine:
        assert await _timeouts(migration_engine) == ("0", "0", "0")


@pytest.mark.parametrize("error", [None, ZeroDivisionError()], ids=["normally", "after-an-error"])
async def test_an_opened_engine_is_closed_at_the_end(migrated_test_database_url: SecretStr, error: ZeroDivisionError | None) -> None:
    closed_engines: list[object] = []

    with nullcontext() if error is None else pytest.raises(ZeroDivisionError):
        async with open_database_engine(migrated_test_database_url) as database_engine:
            event.listen(database_engine.sync_engine, "engine_disposed", closed_engines.append)
            if error is not None:
                raise error

    assert len(closed_engines) == 1


@pytest.mark.parametrize("with_query_timeouts", [True, False])
async def test_times_come_back_in_utc(migrated_test_database_url: SecretStr, *, with_query_timeouts: bool) -> None:
    """The source must be the connection, so this also fails on a server that is set to UTC itself."""
    engine = create_database_engine(migrated_test_database_url, with_query_timeouts=with_query_timeouts)
    try:
        async with engine.connect() as connection:
            time_zone = await connection.execute(text("SELECT setting, source FROM pg_settings WHERE name = 'TimeZone'"))
            assert time_zone.one() == ("UTC", "client")
    finally:
        await engine.dispose()


async def _timeouts(database_engine: AsyncEngine) -> tuple[str, str, str]:
    async with database_engine.connect() as connection:
        statement_timeout = (await connection.execute(text("SHOW statement_timeout"))).scalar_one()
        lock_timeout = (await connection.execute(text("SHOW lock_timeout"))).scalar_one()
        idle_timeout = (await connection.execute(text("SHOW idle_in_transaction_session_timeout"))).scalar_one()
    return statement_timeout, lock_timeout, idle_timeout
