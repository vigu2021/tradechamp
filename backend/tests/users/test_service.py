import asyncio
from typing import Final
from uuid import uuid4

import anyio
import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors.codes import AppError
from app.users.errors import UserError
from app.users.models import Role, User
from app.users.service import create_user, find_user_by_email

pytestmark = pytest.mark.anyio

FAKE_PASSWORD_HASH: Final = "fake-password-hash-6e1f"
OTHER_FAKE_PASSWORD_HASH: Final = "fake-password-hash-0b7c"
LOCK_WAIT_TIMEOUT_SECONDS: Final = 5


async def test_create_user_stores_a_trimmed_lowercase_email(database_session: AsyncSession) -> None:
    user = await create_user(database_session, email="  Bob@Example.COM ", password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    assert user.id > 0
    assert user.email == "bob@example.com"
    assert user.created_at is not None


@pytest.mark.parametrize("role", list(Role))
async def test_create_user_accepts_every_role(database_session: AsyncSession, role: Role) -> None:
    """Fails if a role is added to `Role` without a migration updating the database's CHECK."""
    user = await create_user(database_session, email=f"{role}@example.com", password_hash=FAKE_PASSWORD_HASH, role=role)

    assert user.role is role


async def test_create_user_leaves_the_commit_to_the_caller(database_session: AsyncSession) -> None:
    await create_user(database_session, email="rollback@example.com", password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    await database_session.rollback()

    assert await find_user_by_email(database_session, "rollback@example.com") is None


async def test_find_user_by_email_ignores_case_and_spaces(database_session: AsyncSession) -> None:
    created_user = await create_user(database_session, email="bob@example.com", password_hash=FAKE_PASSWORD_HASH, role=Role.ADMIN)
    created_user_id = created_user.id
    database_session.expunge_all()

    found_user = await find_user_by_email(database_session, " BOB@example.com")

    assert found_user is not None
    assert found_user.id == created_user_id
    assert found_user.role is Role.ADMIN


async def test_find_user_by_email_returns_none_for_an_unknown_email(database_session: AsyncSession) -> None:
    assert await find_user_by_email(database_session, "nobody@example.com") is None


@pytest.mark.parametrize("second_email", ["bob@example.com", "BOB@Example.com "], ids=["same", "case-variant"])
async def test_create_user_refuses_a_taken_email_and_leaves_the_account_unchanged(
    database_session: AsyncSession, second_email: str
) -> None:
    existing_user = await create_user(database_session, email="bob@example.com", password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    with pytest.raises(AppError) as raised:
        await create_user(database_session, email=second_email, password_hash=OTHER_FAKE_PASSWORD_HASH, role=Role.ADMIN)

    assert raised.value.error_code is UserError.EMAIL_TAKEN
    await database_session.refresh(existing_user)
    assert existing_user.role is Role.VIEWER
    assert existing_user.password_hash == FAKE_PASSWORD_HASH


async def test_a_signup_waits_for_a_concurrent_one_with_the_same_email(database_engine: AsyncEngine) -> None:
    """Two real transactions: the second insert blocks on the email until the first commits, then is refused."""
    email = f"race-{uuid4().hex}@example.com"
    try:
        async with AsyncSession(database_engine) as first_session, AsyncSession(database_engine) as second_session:
            first_process_id = await _postgres_process_id(first_session)
            second_process_id = await _postgres_process_id(second_session)
            await create_user(first_session, email=email, password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)
            second_signup = asyncio.create_task(
                create_user(second_session, email=email, password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)
            )
            await _wait_until_blocked(database_engine, blocked=second_process_id, blocker=first_process_id)
            await first_session.commit()

            with pytest.raises(AppError) as raised:
                await second_signup

        assert raised.value.error_code is UserError.EMAIL_TAKEN
        assert await _count_users_with_email(database_engine, email) == 1
    finally:
        async with database_engine.begin() as connection:
            await connection.execute(delete(User).where(User.email == email))


async def _postgres_process_id(database_session: AsyncSession) -> int:
    """The Postgres process serving this session, which keeps its connection until its transaction ends."""
    return (await database_session.execute(text("SELECT pg_backend_pid()"))).scalar_one()


async def _wait_until_blocked(database_engine: AsyncEngine, *, blocked: int, blocker: int) -> None:
    """Poll Postgres until one process waits on a lock the other holds, so the test never relies on timing."""
    is_blocked = text("SELECT :blocker = ANY(pg_blocking_pids(:blocked))").bindparams(blocker=blocker, blocked=blocked)
    with anyio.fail_after(LOCK_WAIT_TIMEOUT_SECONDS):
        async with database_engine.connect() as connection:
            while True:
                if await connection.scalar(is_blocked):
                    return
                await anyio.sleep(0.01)


async def _count_users_with_email(database_engine: AsyncEngine, email: str) -> int:
    async with database_engine.connect() as connection:
        return await connection.scalar(select(func.count()).select_from(User).where(User.email == email)) or 0
