import psycopg.errors
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.users.models import ROLE_CHECK_CONSTRAINT

pytestmark = pytest.mark.anyio

FAKE_PASSWORD_HASH = "fake-password-hash-6e1f"


async def test_postgres_refuses_an_unknown_role(database_session: AsyncSession) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO users (email, password_hash, role) VALUES ('role@example.com', :password_hash, 'owner')"),
            {"password_hash": FAKE_PASSWORD_HASH},
        )

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == ROLE_CHECK_CONSTRAINT


async def test_postgres_refuses_a_chosen_id(database_session: AsyncSession) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO users (id, email, password_hash, role) VALUES (1, 'id@example.com', :password_hash, 'viewer')"),
            {"password_hash": FAKE_PASSWORD_HASH},
        )

    assert isinstance(raised.value.orig, psycopg.errors.GeneratedAlways)
