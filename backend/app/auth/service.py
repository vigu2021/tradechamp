"""Signup, login and logout: the steps across Postgres (who you are) and Valkey (that you're logged in).
Also creating admins, for the `create-admin` command.

Every change to who is logged in is logged here as one auth event, with `user_id` and `ip`; creating an admin
is logged with `user_id` only, since it comes from the server's shell, not a request."""

from dataclasses import dataclass

import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.errors import AuthError
from app.auth.passwords import hash_password, password_matches
from app.auth.rate_limit import reserve_login_attempt, reserve_signup_attempt, take_back_login_attempt
from app.auth.sessions import create_login_session, delete_all_login_sessions, delete_login_session
from app.core.errors.codes import AppError
from app.users.models import Role, User
from app.users.service import create_user, find_user_by_email, normalize_email

log = structlog.get_logger()


@dataclass(frozen=True)
class Browser:
    """The browser making the request: its IP, and the session token its cookie holds, if any."""

    ip: str
    session_token: str | None


@dataclass(frozen=True)
class SignedInUser:
    user: User
    session_token: str


async def sign_up(database_session: AsyncSession, valkey_client: Redis, *, email: str, password: str, browser: Browser) -> SignedInUser:
    """Create a viewer and log them in, ending the browser's previous session if it had one.

    The user is committed only after every Valkey step: if Valkey fails, the request ends without a commit, so
    no user is left behind and a retry works. Raises `AppError` with `UserError.EMAIL_TAKEN` or
    `AuthError.TOO_MANY_ATTEMPTS`.
    """
    # Count the attempt first, so a flood of signups is refused before the slow password hash.
    retry_after_seconds = await reserve_signup_attempt(valkey_client, ip=browser.ip)
    if retry_after_seconds is not None:
        log.info("signup_blocked", ip=browser.ip, retry_after_seconds=retry_after_seconds)
        raise AppError(AuthError.TOO_MANY_ATTEMPTS, retry_after_seconds=retry_after_seconds)

    password_hash = await hash_password(password)
    user = await create_user(database_session, email=email, password_hash=password_hash, role=Role.VIEWER)

    # End the session the browser's cookie holds before creating the new one: nothing could end it later, and a user
    # at the session limit keeps every other device.
    await end_login_session(valkey_client, session_token=browser.session_token, ip=browser.ip)

    # Commit only once the Valkey steps are done, so a Valkey failure leaves no user behind.
    session_token = await create_login_session(valkey_client, user.id)
    await database_session.commit()

    structlog.contextvars.bind_contextvars(user_id=user.id)
    log.info("signup", user_id=user.id, ip=browser.ip)
    return SignedInUser(user=user, session_token=session_token)


async def log_in(database_session: AsyncSession, valkey_client: Redis, *, email: str, password: str, browser: Browser) -> SignedInUser:
    """Check the password and create a session, ending the browser's previous session if it had one.

    The attempt is counted before the password is checked; once let through, it stays counted only if the password
    is wrong.
    Raises `AppError` with `AuthError.TOO_MANY_ATTEMPTS` or `AuthError.INVALID_CREDENTIALS`.
    """
    normalized_email = normalize_email(email)

    # Count the attempt first, so parallel attempts can't all slip under the limit.
    login_attempt = await reserve_login_attempt(valkey_client, email=normalized_email, ip=browser.ip)
    if refusal := login_attempt.refusal:
        log.info("login_blocked", ip=browser.ip, full_counter=refusal.full_counter, retry_after_seconds=refusal.retry_after_seconds)
        raise AppError(AuthError.TOO_MANY_ATTEMPTS, retry_after_seconds=refusal.retry_after_seconds)

    # If the password couldn't be checked (an outage, a bug), take the attempt back so nobody gets locked out.
    try:
        # Load the user, then close the session: the password check is slow CPU work, and holding a pooled connection
        # through it would starve other requests. The loaded user stays readable after closing.
        user = await find_user_by_email(database_session, normalized_email)
        await database_session.close()

        # Always run the check, even for an unknown email (against a dummy hash), so both take the same time.
        password_verified = await password_matches(password, user.password_hash if user is not None else None)
    except Exception:
        await take_back_login_attempt(valkey_client, login_attempt, email=normalized_email, ip=browser.ip, succeeded=False)
        raise

    if user is None:
        log.info("login_failed", ip=browser.ip)
        raise AppError(AuthError.INVALID_CREDENTIALS)

    if not password_verified:
        log.info("login_failed", user_id=user.id, ip=browser.ip)
        raise AppError(AuthError.INVALID_CREDENTIALS)

    await take_back_login_attempt(valkey_client, login_attempt, email=normalized_email, ip=browser.ip, succeeded=True)

    # End the session the browser's cookie holds before creating the new one: nothing could end it later, and a user
    # at the session limit keeps every other device.
    await end_login_session(valkey_client, session_token=browser.session_token, ip=browser.ip)
    session_token = await create_login_session(valkey_client, user.id)

    structlog.contextvars.bind_contextvars(user_id=user.id)
    log.info("login", user_id=user.id, ip=browser.ip)
    return SignedInUser(user=user, session_token=session_token)


async def end_login_session(valkey_client: Redis, *, session_token: str | None, ip: str) -> None:
    """End one browser's session. Does nothing if there is none, and only a session it really ended is logged."""
    if session_token is None:
        return

    ended_user_id = await delete_login_session(valkey_client, session_token)
    if ended_user_id is None:
        return

    structlog.contextvars.bind_contextvars(user_id=ended_user_id)
    log.info("logout", user_id=ended_user_id, ip=ip)


async def end_all_login_sessions(valkey_client: Redis, *, user_id: int, ip: str) -> None:
    """End every session of the user, in all browsers."""
    ended_sessions = await delete_all_login_sessions(valkey_client, user_id)
    log.info("logout_all", user_id=user_id, ip=ip, ended_sessions=ended_sessions)


async def create_admin(database_session: AsyncSession, *, email: str, password: str) -> User:
    """Create and commit an admin account. Only the `create-admin` command calls this: signup never makes admins.

    Raises `AppError(UserError.EMAIL_TAKEN)` if the email already has an account, whatever its role: an existing
    account is never promoted, since anyone could have signed up with that email first.
    """
    password_hash = await hash_password(password)
    admin = await create_user(database_session, email=email, password_hash=password_hash, role=Role.ADMIN)
    await database_session.commit()

    log.info("admin_created", user_id=admin.id)
    return admin
