from typing import Final

import psycopg.errors
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.anyio

FAKE_PASSWORD_HASH: Final = "fake-password-hash-6e1f"


@pytest.mark.parametrize(
    "email", [" bob@example.com", "bob@example.com ", "Bob@example.com"], ids=["leading space", "trailing space", "uppercase"]
)
async def test_postgres_refuses_an_email_that_is_not_trimmed_and_lowercase(database_session: AsyncSession, email: str) -> None:
    """The service normalizes emails; this guard catches anything that writes to the table without it."""
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO users (email, password_hash, role) VALUES (:email, :password_hash, 'viewer')"),
            {"email": email, "password_hash": FAKE_PASSWORD_HASH},
        )

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == "users_email_normalized_check"


async def test_postgres_refuses_an_unknown_role(database_session: AsyncSession) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO users (email, password_hash, role) VALUES ('role@example.com', :password_hash, 'owner')"),
            {"password_hash": FAKE_PASSWORD_HASH},
        )

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == "users_role_check"


async def test_postgres_refuses_a_chosen_id(database_session: AsyncSession) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO users (id, email, password_hash, role) VALUES (1, 'id@example.com', :password_hash, 'viewer')"),
            {"password_hash": FAKE_PASSWORD_HASH},
        )

    assert isinstance(raised.value.orig, psycopg.errors.GeneratedAlways)
