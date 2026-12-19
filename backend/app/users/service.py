"""Create and find users. Every function takes the caller's database session and never commits."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors.codes import AppError
from app.users import crud
from app.users.errors import UserError
from app.users.models import Role, User


def normalize_email(email: str) -> str:
    """Trim and lowercase an email, so `Bob@X.com ` and `bob@x.com` are the same account."""
    return email.strip().lower()


async def create_user(database_session: AsyncSession, *, email: str, password_hash: str, role: Role) -> User:
    """Create a user without committing: the caller commits once its other steps succeed.

    Raises `AppError(UserError.EMAIL_TAKEN)` if the email already has an account, including one created
    at the same moment by another request.
    """
    created_user = await crud.insert_user_unless_email_taken(
        database_session, email=normalize_email(email), password_hash=password_hash, role=role
    )
    if created_user is None:
        raise AppError(UserError.EMAIL_TAKEN)
    return created_user


async def find_user_by_id(database_session: AsyncSession, user_id: int) -> User | None:
    return await crud.select_user_by_id(database_session, user_id)


async def find_user_by_email(database_session: AsyncSession, email: str) -> User | None:
    return await crud.select_user_by_email(database_session, normalize_email(email))
