import anyio
import psycopg.errors
import pytest
import sqlalchemy.exc
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import create_database_engine

pytestmark = pytest.mark.anyio


async def test_a_query_blocked_by_a_lock_gives_up_after_the_lock_timeout(database_engine: AsyncEngine) -> None:
    async with database_engine.connect() as locking_connection, database_engine.connect() as blocked_connection:
        await locking_connection.execute(text("LOCK TABLE users IN ACCESS EXCLUSIVE MODE"))

        with anyio.fail_after(4), pytest.raises(sqlalchemy.exc.OperationalError) as raised:
            await blocked_connection.execute(text("SELECT count(*) FROM users"))

    assert isinstance(raised.value.orig, psycopg.errors.LockNotAvailable)


async def test_api_connections_have_query_timeouts(database_engine: AsyncEngine) -> None:
    assert await _timeouts(database_engine) == ("5s", "2s", "10s")


async def test_migration_connections_have_no_query_timeouts(migrated_test_database_url: SecretStr) -> None:
    migration_engine = create_database_engine(migrated_test_database_url, with_query_timeouts=False)
    try:
        assert await _timeouts(migration_engine) == ("0", "0", "0")
    finally:
        await migration_engine.dispose()


async def _timeouts(database_engine: AsyncEngine) -> tuple[str, str, str]:
    async with database_engine.connect() as connection:
        statement_timeout = (await connection.execute(text("SHOW statement_timeout"))).scalar_one()
        lock_timeout = (await connection.execute(text("SHOW lock_timeout"))).scalar_one()
        idle_timeout = (await connection.execute(text("SHOW idle_in_transaction_session_timeout"))).scalar_one()
    return statement_timeout, lock_timeout, idle_timeout
