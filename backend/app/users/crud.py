"""Database queries for users. No business rules: callers pass emails already normalized."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.users.models import Role, User


async def insert_user_unless_email_taken(database_session: AsyncSession, *, email: str, password_hash: str, role: Role) -> User | None:
    """Insert a user, or nothing if the email already has an account. Returns the new user, or None.

    If another transaction is inserting the same email, Postgres waits for it to finish first.
    """
    insert_unless_email_taken = (
        insert(User)
        .values(email=email, password_hash=password_hash, role=role)
        .on_conflict_do_nothing(index_elements=[User.email])
        .returning(User)
    )
    return await database_session.scalar(insert_unless_email_taken)


async def select_user_by_id(database_session: AsyncSession, user_id: int) -> User | None:
    return await database_session.get(User, user_id)


async def select_user_by_email(database_session: AsyncSession, email: str) -> User | None:
    return await database_session.scalar(select(User).where(User.email == email))
