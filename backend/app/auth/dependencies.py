"""Route dependencies: who is logged in, and whether they are an admin."""

from typing import Annotated

import structlog
from fastapi import Cookie, Depends, Request, Response

from app.auth.errors import AuthError
from app.auth.sessions import SESSION_LIFETIME_SECONDS, find_session_user_id
from app.core.config import AppSettings
from app.core.db import DatabaseSession
from app.core.errors.codes import AppError
from app.core.valkey import ValkeyClient
from app.users.models import Role, User
from app.users.service import find_user_by_id

SESSION_COOKIE_NAME = "tradechamp_session"
UNKNOWN_CLIENT_IP = "unknown"

SessionToken = Annotated[str | None, Cookie(alias=SESSION_COOKIE_NAME)]


async def get_current_user(database_session: DatabaseSession, valkey_client: ValkeyClient, session_token: SessionToken = None) -> User:
    """The logged-in user. Their ID is added to every log line of the request, including the access line.

    Raises `AppError(AuthError.NOT_AUTHENTICATED)` when there is no valid session. If Valkey is down, its
    connection error propagates and becomes a 503: an outage is never treated as "logged out".
    """
    user_id = await find_session_user_id(valkey_client, session_token) if session_token is not None else None
    user = await find_user_by_id(database_session, user_id) if user_id is not None else None
    if user is None:
        raise AppError(AuthError.NOT_AUTHENTICATED)
    structlog.contextvars.bind_contextvars(user_id=user.id)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_admin(current_user: CurrentUser) -> User:
    """The logged-in user, if an admin. Raises `AppError(AuthError.FORBIDDEN)` for anyone else."""
    if current_user.role is not Role.ADMIN:
        raise AppError(AuthError.FORBIDDEN)
    return current_user


AdminUser = Annotated[User, Depends(require_admin)]


async def get_client_ip(request: Request) -> str:
    """The caller's IP, for the login rate limit. Uvicorn trusts forwarding headers only from the front door."""
    return request.client.host if request.client is not None else UNKNOWN_CLIENT_IP


ClientIp = Annotated[str, Depends(get_client_ip)]


class SessionCookieWriter:
    """Sets and clears the session cookie on this request's response: `HttpOnly`, `SameSite=Lax`, for 30 days,
    and `Secure` unless `SESSION_COOKIE_SECURE` is off (local development over plain HTTP)."""

    def __init__(self, response: Response, settings: AppSettings) -> None:
        self._response = response
        self._secure = settings.session_cookie_secure

    def set(self, session_token: str) -> None:
        self._response.set_cookie(
            SESSION_COOKIE_NAME,
            session_token,
            max_age=SESSION_LIFETIME_SECONDS,
            path="/",
            secure=self._secure,
            httponly=True,
            samesite="lax",
        )

    def clear(self) -> None:
        self._response.delete_cookie(SESSION_COOKIE_NAME, path="/", secure=self._secure, httponly=True, samesite="lax")


SessionCookie = Annotated[SessionCookieWriter, Depends()]
