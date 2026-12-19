"""Signup and login: the steps across Postgres (who you are) and Valkey (that you're logged in)."""

from dataclasses import dataclass

import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.auth.passwords import hash_password, password_matches
from app.auth.rate_limit import release_login_attempts, reserve_login_attempt
from app.auth.sessions import create_session
from app.core.errors.codes import AppError
from app.users.models import Role, User
from app.users.service import create_user, find_user_by_email, normalize_email

log = structlog.get_logger()


@dataclass(frozen=True)
class SignedInUser:
    user: User
    session_token: str


async def sign_up(database_session: AsyncSession, valkey_client: Redis, *, email: str, password: str, ip: str) -> SignedInUser:
    """Create a viewer and log them in.

    The user is committed only after the session exists in Valkey: if Valkey fails, the request ends
    without a commit, so no user is left behind and a retry works. Raises `AppError(UserError.EMAIL_TAKEN)`.
    """
    password_hash = await hash_password(password)
    user = await create_user(database_session, email=email, password_hash=password_hash, role=Role.VIEWER)

    # Commit only once the session exists, so a Valkey failure leaves no user behind.
    session_token = await create_session(valkey_client, user.id)
    await database_session.commit()

    structlog.contextvars.bind_contextvars(user_id=user.id)
    log.info("signup", user_id=user.id, ip=ip)
    return SignedInUser(user=user, session_token=session_token)


async def log_in(database_session: AsyncSession, valkey_client: Redis, *, email: str, password: str, ip: str) -> SignedInUser:
    """Check the password and create a session.

    The attempt is counted before the password is checked, and stays counted if the login fails.
    An unknown email still runs a password check, so timing doesn't reveal which emails have accounts.
    The session's transaction (only a read) is rolled back before the slow password check, so waiting logins
    don't hold pooled connections. Raises `AppError` with `AuthError.TOO_MANY_ATTEMPTS` or `AuthError.INVALID_CREDENTIALS`.
    """
    normalized_email = normalize_email(email)

    # Count the attempt first, so parallel attempts can't all slip under the limit.
    login_attempt = await reserve_login_attempt(valkey_client, email=normalized_email, ip=ip)
    if not login_attempt.allowed:
        log.info("login_blocked", ip=ip)
        raise AppError(AuthError.TOO_MANY_ATTEMPTS)

    # Load the user, then free the pooled connection; expunged, the user stays readable after the rollback.
    user = await find_user_by_email(database_session, normalized_email)
    if user is not None:
        database_session.expunge(user)
    await database_session.rollback()

    # Always run the check, even for an unknown email (against a dummy hash), so both take the same time.
    password_is_right = await password_matches(password, user.password_hash if user is not None else None)
    if user is None or not password_is_right:
        log.info("login_failed", user_id=user.id if user is not None else None, ip=ip)
        raise AppError(AuthError.INVALID_CREDENTIALS)

    # Logged in: refund the attempt, start a session, and tag this request's log lines with the user.
    await release_login_attempts(valkey_client, login_attempt, email=normalized_email, ip=ip)
    session_token = await create_session(valkey_client, user.id)
    structlog.contextvars.bind_contextvars(user_id=user.id)
    return SignedInUser(user=user, session_token=session_token)
