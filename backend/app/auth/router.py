"""Signup, login, logout and "who am I". Sessions travel in an `HttpOnly` cookie."""

from fastapi import APIRouter, status

from app.auth import service
from app.auth.dependencies import BrowserMakingRequest, CurrentUser, SessionCookie
from app.auth.errors import AuthError
from app.auth.schemas import LoginRequest, SignupRequest, UserResponse
from app.core.db import DatabaseSession
from app.core.errors.codes import CoreError
from app.core.errors.response import documented_errors
from app.core.valkey import ValkeyClient
from app.users.errors import UserError

router = APIRouter(prefix="/auth", tags=["auth"], responses=documented_errors(CoreError.SERVICE_UNAVAILABLE))


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    responses=documented_errors(
        CoreError.ORIGIN_NOT_ALLOWED, CoreError.VALIDATION_ERROR, UserError.EMAIL_TAKEN, AuthError.TOO_MANY_ATTEMPTS
    ),
)
async def signup(
    signup_request: SignupRequest,
    database_session: DatabaseSession,
    valkey_client: ValkeyClient,
    session_cookie: SessionCookie,
    browser: BrowserMakingRequest,
) -> UserResponse:
    """Create a viewer account and log in. Answers 409 `email_taken` if the email has an account, or 429
    `too_many_attempts` past the signups allowed per IP."""
    signed_in_user = await service.sign_up(
        database_session, valkey_client, email=signup_request.email, password=signup_request.password, browser=browser
    )
    session_cookie.set(signed_in_user.session_token)
    return UserResponse.model_validate(signed_in_user.user)


@router.post(
    "/login",
    responses=documented_errors(
        CoreError.ORIGIN_NOT_ALLOWED, CoreError.VALIDATION_ERROR, AuthError.INVALID_CREDENTIALS, AuthError.TOO_MANY_ATTEMPTS
    ),
)
async def login(
    login_request: LoginRequest,
    database_session: DatabaseSession,
    valkey_client: ValkeyClient,
    session_cookie: SessionCookie,
    browser: BrowserMakingRequest,
) -> UserResponse:
    """Log in. Answers 401 `invalid_credentials`, or 429 `too_many_attempts` over the rate limit."""
    signed_in_user = await service.log_in(
        database_session, valkey_client, email=login_request.email, password=login_request.password, browser=browser
    )
    session_cookie.set(signed_in_user.session_token)
    return UserResponse.model_validate(signed_in_user.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=documented_errors(CoreError.ORIGIN_NOT_ALLOWED))
async def logout(valkey_client: ValkeyClient, session_cookie: SessionCookie, browser: BrowserMakingRequest) -> None:
    """End this browser's session. Succeeds even if it was already gone."""
    await service.end_login_session(valkey_client, session_token=browser.session_token, ip=browser.ip)
    session_cookie.clear()


@router.post(
    "/logout-all",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=documented_errors(CoreError.ORIGIN_NOT_ALLOWED, AuthError.NOT_AUTHENTICATED),
)
async def logout_all(
    current_user: CurrentUser, valkey_client: ValkeyClient, session_cookie: SessionCookie, browser: BrowserMakingRequest
) -> None:
    """End every session of the logged-in user, in all browsers."""
    await service.end_all_login_sessions(valkey_client, user_id=current_user.id, ip=browser.ip)
    session_cookie.clear()


@router.get("/me", responses=documented_errors(AuthError.NOT_AUTHENTICATED))
async def me(current_user: CurrentUser) -> UserResponse:
    """The logged-in user. Never cached (see `CurrentUser`), so a shared browser can't show the previous user."""
    return UserResponse.model_validate(current_user)
