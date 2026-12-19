"""Route dependencies: who is logged in, and whether they are an admin."""

from typing import Annotated, Final

import structlog
from fastapi import Depends, Request, Response

from app.auth.errors import AuthError
from app.auth.service import Browser
from app.auth.sessions import SESSION_LIFETIME_SECONDS, find_session_user_id
from app.core.config import AppSettings, Settings
from app.core.db import DatabaseSession
from app.core.errors.codes import AppError
from app.core.valkey import ValkeyClient
from app.users.models import Role, User
from app.users.service import find_user_by_id

SESSION_COOKIE_NAME: Final = "tradechamp_session"
SECURE_SESSION_COOKIE_NAME: Final = f"__Host-{SESSION_COOKIE_NAME}"
UNKNOWN_CLIENT_IP: Final = "unknown"


async def get_current_user(
    response: Response, database_session: DatabaseSession, valkey_client: ValkeyClient, session_token: SessionToken
) -> User:
    """The logged-in user. Their ID is added to every log line of the request, including the access line.

    The lookup's transaction is ended at once, so a slow route never holds a pooled connection for it, and the
    response is marked `no-store`: a page for one user is never cached for the next.

    Raises `AppError(AuthError.NOT_AUTHENTICATED)` when there is no valid session. If Valkey is down, its
    connection error propagates and becomes a 503: an outage is never treated as "logged out".
    """
    if session_token is None:
        raise AppError(AuthError.NOT_AUTHENTICATED)

    # The session expired, was ended, or never existed.
    user_id = await find_session_user_id(valkey_client, session_token)
    if user_id is None:
        raise AppError(AuthError.NOT_AUTHENTICATED)

    # The session points at a user that no longer exists (deleted, or signup's commit failed).
    user = await find_user_by_id(database_session, user_id)
    if user is None:
        raise AppError(AuthError.NOT_AUTHENTICATED)

    # End the lookup's transaction (the user stays loaded: `expire_on_commit=False`); later queries start a new one.
    await database_session.commit()
    response.headers["Cache-Control"] = "no-store"

    # Logged in: tag every log line of this request with the user.
    structlog.contextvars.bind_contextvars(user_id=user.id)
    return user


async def require_admin(current_user: CurrentUser) -> User:
    """The logged-in user, if an admin. Raises `AppError(AuthError.FORBIDDEN)` for anyone else."""
    if current_user.role is not Role.ADMIN:
        raise AppError(AuthError.FORBIDDEN)
    return current_user


async def get_session_token(request: Request, settings: AppSettings) -> str | None:
    """The session token from this request's cookie, if any (see `session_cookie_name`)."""
    return request.cookies.get(session_cookie_name(settings))


def session_cookie_name(settings: Settings) -> str:
    """`__Host-tradechamp_session` over HTTPS: browsers then refuse a cookie of that name set by any other subdomain,
    so a sibling site can't plant its own session. Plain HTTP (local development) can't use the prefix."""
    return SECURE_SESSION_COOKIE_NAME if settings.session_cookie_secure else SESSION_COOKIE_NAME


async def browser_from_request(request: Request, session_token: SessionToken) -> Browser:
    """The browser making the request: its IP (for the rate limit and audit lines) and its session cookie, if any.

    The IP is the connection's; Uvicorn trusts forwarding headers only from the front door.
    """
    client_ip = request.client.host if request.client is not None else UNKNOWN_CLIENT_IP
    return Browser(ip=client_ip, session_token=session_token)


class SessionCookieWriter:
    """Sets and clears the session cookie on this request's response: `HttpOnly`, `SameSite=Lax`, for 7 days,
    and `Secure` unless `SESSION_COOKIE_SECURE` is off (local development over plain HTTP)."""

    def __init__(self, response: Response, settings: AppSettings) -> None:
        self._response = response
        self._secure = settings.session_cookie_secure
        self._name = session_cookie_name(settings)

    def set(self, session_token: str) -> None:
        self._response.set_cookie(
            self._name, session_token, max_age=SESSION_LIFETIME_SECONDS, path="/", secure=self._secure, httponly=True, samesite="lax"
        )

    def clear(self) -> None:
        self._response.delete_cookie(self._name, path="/", secure=self._secure, httponly=True, samesite="lax")


# What routes put in their signatures. Annotations are read lazily (Python 3.14), so these can sit below their use.
SessionToken = Annotated[str | None, Depends(get_session_token)]
CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
SessionCookie = Annotated[SessionCookieWriter, Depends()]
BrowserMakingRequest = Annotated[Browser, Depends(browser_from_request)]
