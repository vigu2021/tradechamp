"""Signup, login, logout and "who am I". Sessions travel in an `HttpOnly` cookie."""

import structlog
from fastapi import APIRouter, Response, status

from app.auth import service
from app.auth.dependencies import ClientIp, CurrentUser, SessionCookie, SessionToken
from app.auth.schemas import LoginRequest, SignupRequest, UserResponse
from app.auth.sessions import delete_all_sessions, delete_session
from app.core.db import DatabaseSession
from app.core.valkey import ValkeyClient

router = APIRouter(prefix="/auth", tags=["auth"])

log = structlog.get_logger()


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(
    signup_request: SignupRequest,
    database_session: DatabaseSession,
    valkey_client: ValkeyClient,
    session_cookie: SessionCookie,
    client_ip: ClientIp,
) -> UserResponse:
    """Create a viewer account and log in. Answers 409 `email_taken` if the email has an account."""
    signed_in_user = await service.sign_up(
        database_session, valkey_client, email=signup_request.email, password=signup_request.password, ip=client_ip
    )
    session_cookie.set(signed_in_user.session_token)
    return UserResponse.model_validate(signed_in_user.user)


@router.post("/login")
async def login(
    login_request: LoginRequest,
    database_session: DatabaseSession,
    valkey_client: ValkeyClient,
    session_cookie: SessionCookie,
    client_ip: ClientIp,
) -> UserResponse:
    """Log in. Answers 401 `invalid_credentials`, or 429 `too_many_attempts` over the rate limit."""
    signed_in_user = await service.log_in(
        database_session, valkey_client, email=login_request.email, password=login_request.password, ip=client_ip
    )
    session_cookie.set(signed_in_user.session_token)
    return UserResponse.model_validate(signed_in_user.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(valkey_client: ValkeyClient, session_cookie: SessionCookie, session_token: SessionToken = None) -> None:
    """End this browser's session. Succeeds even if it was already gone."""
    if session_token is not None:
        await delete_session(valkey_client, session_token)
    session_cookie.clear()


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(current_user: CurrentUser, valkey_client: ValkeyClient, session_cookie: SessionCookie, client_ip: ClientIp) -> None:
    """End every session of the logged-in user, in all browsers."""
    ended_sessions = await delete_all_sessions(valkey_client, current_user.id)
    log.info("logout_all", user_id=current_user.id, ip=client_ip, ended_sessions=ended_sessions)
    session_cookie.clear()


@router.get("/me")
async def me(response: Response, current_user: CurrentUser) -> UserResponse:
    """The logged-in user. Never cached, so a shared browser can't show the previous user."""
    response.headers["Cache-Control"] = "no-store"
    return UserResponse.model_validate(current_user)
