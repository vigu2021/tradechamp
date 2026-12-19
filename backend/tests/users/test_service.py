import asyncio

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors.codes import AppError
from app.users.errors import UserError
from app.users.models import Role, User
from app.users.service import create_user, find_user_by_email, normalize_email

pytestmark = pytest.mark.anyio

FAKE_PASSWORD_HASH = "fake-password-hash-6e1f"


async def test_create_user_stores_a_trimmed_lowercase_email(database_session: AsyncSession) -> None:
    user = await create_user(database_session, email="  Bob@Example.COM ", password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    assert user.id > 0
    assert user.email == "bob@example.com"
    assert user.role is Role.VIEWER
    assert user.created_at is not None


async def test_find_user_by_email_ignores_case_and_spaces(database_session: AsyncSession) -> None:
    created_user = await create_user(database_session, email="bob@example.com", password_hash=FAKE_PASSWORD_HASH, role=Role.ADMIN)

    found_user = await find_user_by_email(database_session, " BOB@example.com")

    assert found_user is created_user


async def test_find_user_by_email_returns_none_for_an_unknown_email(database_session: AsyncSession) -> None:
    assert await find_user_by_email(database_session, "nobody@example.com") is None


@pytest.mark.parametrize("second_email", ["bob@example.com", "BOB@Example.com "], ids=["same", "case-variant"])
async def test_create_user_refuses_a_taken_email(database_session: AsyncSession, second_email: str) -> None:
    await create_user(database_session, email="bob@example.com", password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    with pytest.raises(AppError) as raised:
        await create_user(database_session, email=second_email, password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    assert raised.value.error_code is UserError.EMAIL_TAKEN


async def test_two_signups_at_once_create_one_user(database_engine: AsyncEngine) -> None:
    """Two real transactions: the second insert waits on the email's unique index until the first commits."""
    email = "race@example.com"
    try:
        signup_outcomes = await asyncio.gather(_signup(database_engine, email), _signup(database_engine, email), return_exceptions=True)

        created_users = [outcome for outcome in signup_outcomes if isinstance(outcome, User)]
        refusals = [outcome for outcome in signup_outcomes if isinstance(outcome, AppError)]
        assert len(created_users) == 1
        assert [refusal.error_code for refusal in refusals] == [UserError.EMAIL_TAKEN]
    finally:
        async with database_engine.begin() as connection:
            await connection.execute(delete(User).where(User.email == normalize_email(email)))


async def _signup(database_engine: AsyncEngine, email: str) -> User:
    async with AsyncSession(database_engine, expire_on_commit=False) as session:
        user = await create_user(session, email=email, password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)
        await session.commit()
        return user
