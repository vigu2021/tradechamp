"""Route dependencies: who is logged in, and whether they are an admin."""

import ipaddress
from dataclasses import dataclass
from typing import Annotated, Final

import structlog
from fastapi import Depends, Request, Response
from redis.asyncio import Redis
from starlette.requests import HTTPConnection

from app.auth.errors import AuthError
from app.auth.service import Browser
from app.auth.sessions import SESSION_LIFETIME_SECONDS, find_login_session_user_id
from app.core.config import AppSettings, Settings
from app.core.db import DatabaseSessionFactory
from app.core.errors.codes import AppError
from app.core.valkey import ValkeyClient
from app.users.models import Role, User
from app.users.service import find_user_by_id

SESSION_COOKIE_NAME: Final = "tradechamp_session"
SECURE_SESSION_COOKIE_NAME: Final = f"__Host-{SESSION_COOKIE_NAME}"
UNKNOWN_CLIENT_IP: Final = "unknown"


@dataclass(frozen=True)
class AuthenticatedUser:
    """Who is logged in, as auth vouches for it: a plain value, not a database row.

    Routes use it to know who is calling (`id`, mostly to filter by owner). Code that changes the user itself
    loads the row through `users/service.py`.
    """

    id: int
    email: str
    role: Role


async def get_current_user(
    response: Response, database_session_factory: DatabaseSessionFactory, valkey_client: ValkeyClient, session_token: SessionToken
) -> AuthenticatedUser:
    """The logged-in user. Their ID is added to every log line of the request, including the access line.

    The user is looked up in a short session of its own, closed before the route runs, so the route's own
    `DatabaseSession` is untouched until the route queries. The response built from the route's return value is
    marked `no-store`, so a page for one user is never cached for the next; error responses and a `Response` the
    route returns itself don't get it.

    Raises `AppError(AuthError.NOT_AUTHENTICATED)` when there is no valid session. If Valkey is down, its
    connection error propagates and becomes a 503: an outage is never treated as "logged out".
    """
    user = await _find_logged_in_user(database_session_factory, valkey_client, session_token)
    if user is None:
        raise AppError(AuthError.NOT_AUTHENTICATED)

    response.headers["Cache-Control"] = "no-store"
    structlog.contextvars.bind_contextvars(user_id=user.id)
    return AuthenticatedUser(id=user.id, email=user.email, role=user.role)


class LoginCheck:
    """For a websocket: `get_current_user` checked the login when it opened, and this looks again while it stays open."""

    def __init__(self, database_session_factory: DatabaseSessionFactory, valkey_client: ValkeyClient, session_token: SessionToken) -> None:
        self._database_session_factory = database_session_factory
        self._valkey_client = valkey_client
        self._session_token = session_token

    async def is_still_logged_in(self) -> bool:
        """An outage raises, as in `get_current_user`: it is never treated as "logged out"."""
        user = await _find_logged_in_user(self._database_session_factory, self._valkey_client, self._session_token)
        return user is not None


async def require_admin(current_user: CurrentUser) -> None:
    """Raises `AppError(AuthError.FORBIDDEN)` for a logged-in user who isn't an admin."""
    if current_user.role is not Role.ADMIN:
        raise AppError(AuthError.FORBIDDEN)


async def get_session_token(connection: HTTPConnection, settings: AppSettings) -> str | None:
    return connection.cookies.get(session_cookie_name(settings))


def session_cookie_name(settings: Settings) -> str:
    """`__Host-tradechamp_session` over HTTPS: browsers then refuse a cookie of that name set by any other subdomain,
    so a sibling site can't plant its own session. Plain HTTP (local development) can't use the prefix."""
    return SECURE_SESSION_COOKIE_NAME if settings.session_cookie_secure else SESSION_COOKIE_NAME


async def browser_from_request(request: Request, session_token: SessionToken) -> Browser:
    """Uvicorn takes the IP from `X-Forwarded-For` if a trusted proxy sent the request, else from the connection."""
    client_ip = _ip_or_unknown(request.client.host) if request.client is not None else UNKNOWN_CLIENT_IP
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
CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]
SessionLoginCheck = Annotated[LoginCheck, Depends()]
SessionCookie = Annotated[SessionCookieWriter, Depends()]
BrowserMakingRequest = Annotated[Browser, Depends(browser_from_request)]


async def _find_logged_in_user(
    database_session_factory: DatabaseSessionFactory, valkey_client: Redis, session_token: str | None
) -> User | None:
    if session_token is None:
        return None

    user_id = await find_login_session_user_id(valkey_client, session_token)
    if user_id is None:
        return None

    # None if the session points at a user that no longer exists (deleted, or signup's commit failed).
    async with database_session_factory() as lookup_session:
        return await find_user_by_id(lookup_session, user_id)


def _ip_or_unknown(client_host: str) -> str:
    """The client's IP, or `UNKNOWN_CLIENT_IP` for anything else: `X-Forwarded-For` can hold any text, which would
    otherwise reach the logs and Valkey's key names."""
    try:
        ipaddress.ip_address(client_host)
    except ValueError:
        return UNKNOWN_CLIENT_IP

    # Python accepts an IPv6 address with any text after a `%`, such as `fe80::1%eth0`.
    return UNKNOWN_CLIENT_IP if "%" in client_host else client_host
