import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final, cast

import httpx2
import pytest
from fastapi import FastAPI, Response
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as ValkeyConnectionError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from starlette.types import ASGIApp
from uvicorn import Config

from app.auth import service
from app.auth.dependencies import SECURE_SESSION_COOKIE_NAME, SESSION_COOKIE_NAME, UNKNOWN_CLIENT_IP, SessionCookieWriter
from app.auth.passwords import hash_password, password_matches
from app.auth.rate_limit import ATTEMPT_WINDOW_SECONDS, MAX_ATTEMPTS_PER_EMAIL_AND_IP, MAX_SIGNUPS_PER_IP, SIGNUP_WINDOW_SECONDS
from app.auth.sessions import MAX_SESSIONS_PER_USER, create_login_session, find_login_session_user_id
from app.core.config import Settings
from app.core.errors.codes import AppError, CoreError
from app.main import wrap_with_tracing
from app.users.models import Role, User
from app.users.service import create_user
from tests.helpers import (
    FAKE_EMAIL,
    ORIGIN_HEADERS,
    UNREACHABLE_DATABASE_URL,
    UNREACHABLE_VALKEY_URL,
    OpenClient,
    assert_error,
    make_test_settings,
)

pytestmark = pytest.mark.anyio

EMAIL: Final = "bob@example.com"
OTHER_EMAIL: Final = "alice@example.com"
SECURE_COOKIE_NAME_BROWSERS_ENFORCE: Final = "__Host-tradechamp_session"
PASSWORD: Final = "a long enough password"
MISSING_USER_ID: Final = 999_999
TEST_CLIENT_IP: Final = "127.0.0.1"
API_WIDE_ERROR_STATUSES: Final = {"400", "413", "500"}
PLAIN_TEXT_ERROR_STATUS: Final = "413"


@dataclass(frozen=True)
class ForwardedLogin:
    """A login sent on by `sender`, and the client it should count against. `trusted_proxies` is
    `FORWARDED_ALLOW_IPS`; None leaves it unset."""

    sender: str
    forwarded_for: str
    counted_client: str
    trusted_proxies: str | None = None


async def test_signup_creates_a_viewer_and_logs_in(client: httpx2.AsyncClient) -> None:
    response = await _sign_up(client, EMAIL, PASSWORD)

    assert response.status_code == 201
    assert response.json() == {"id": response.json()["id"], "email": EMAIL, "role": "viewer"}
    set_cookie = response.headers["set-cookie"]
    assert set_cookie.startswith(f"{SESSION_COOKIE_NAME}=")
    for cookie_attribute in ("HttpOnly", "Max-Age=604800", "Path=/", "SameSite=lax"):
        assert cookie_attribute in set_cookie
    assert "Secure" not in set_cookie
    assert (await client.get("/auth/me")).json()["email"] == EMAIL


async def test_signup_cannot_choose_a_role(client: httpx2.AsyncClient) -> None:
    response = await client.post("/auth/signup", json={"email": EMAIL, "password": PASSWORD, "role": "admin"}, headers=ORIGIN_HEADERS)

    assert response.json()["role"] == "viewer"


async def test_signup_refuses_a_taken_email(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)

    assert_error(await _sign_up(client, "BOB@example.com", PASSWORD), 409, "email_taken")


async def test_signup_is_refused_past_the_signups_allowed_per_ip(client: httpx2.AsyncClient, database_session: AsyncSession) -> None:
    for signup_number in range(MAX_SIGNUPS_PER_IP):
        await _sign_up(client, f"user{signup_number}@example.com", PASSWORD)

    response = await _sign_up(client, EMAIL, PASSWORD)

    assert_error(response, 429, "too_many_attempts")
    assert 0 < int(response.headers["Retry-After"]) <= SIGNUP_WINDOW_SECONDS
    assert await database_session.scalar(select(User.id).where(User.email == EMAIL)) is None


async def test_signup_refuses_a_short_password(client: httpx2.AsyncClient) -> None:
    error_object = assert_error(await _sign_up(client, EMAIL, "too short"), 422, "validation_error")

    assert [field_error["field"] for field_error in error_object["fields"]] == ["password"]


@pytest.mark.parametrize("write_cookie", [lambda writer: writer.set("a-session-token"), SessionCookieWriter.clear], ids=["set", "clear"])
def test_the_session_cookie_is_secure_when_the_setting_is_on(write_cookie: Callable[[SessionCookieWriter], None]) -> None:
    response = Response()

    write_cookie(SessionCookieWriter(response, make_test_settings().model_copy(update={"session_cookie_secure": True})))

    set_cookie = response.headers["set-cookie"]
    assert set_cookie.startswith(f"{SECURE_SESSION_COOKIE_NAME}=")
    for cookie_attribute in ("Secure", "HttpOnly", "Path=/", "SameSite=lax"):
        assert cookie_attribute in set_cookie
    assert "Domain" not in set_cookie


async def test_login_with_the_right_password_sets_a_new_session(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    client.cookies.clear()

    response = await _log_in(client, " Bob@Example.com", PASSWORD)

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    assert (await client.get("/auth/me")).status_code == 200


async def test_correct_logins_never_count_toward_the_limit(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    await _sign_up(client, EMAIL, PASSWORD)

    statuses = [(await _log_in(client, EMAIL, PASSWORD)).status_code for _ in range(MAX_ATTEMPTS_PER_EMAIL_AND_IP + 1)]

    assert statuses == [200] * (MAX_ATTEMPTS_PER_EMAIL_AND_IP + 1)
    assert await valkey_client.get(f"login_attempts:ip:{TEST_CLIENT_IP}") == "0"


async def test_login_ends_its_database_transaction_before_the_password_check(
    database_session: AsyncSession, valkey_client: Redis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A login waiting for a password check must not hold a pooled database connection."""
    await create_user(database_session, email=EMAIL, password_hash=await hash_password(PASSWORD), role=Role.VIEWER)
    await database_session.commit()
    transaction_open_during_check: list[bool] = []

    async def password_matches_recording_the_transaction(password: str, stored_hash: str | None) -> bool:
        transaction_open_during_check.append(database_session.in_transaction())
        return await password_matches(password, stored_hash)

    monkeypatch.setattr(service, "password_matches", password_matches_recording_the_transaction)

    signed_in_user = await service.log_in(
        database_session, valkey_client, email=EMAIL, password=PASSWORD, browser=service.Browser(ip="203.0.113.7", session_token=None)
    )

    assert transaction_open_during_check == [False]
    assert signed_in_user.user.email == EMAIL


@pytest.mark.parametrize(
    ("email", "password"), [(EMAIL, "the wrong password"), ("nobody@example.com", PASSWORD)], ids=["wrong-password", "unknown-email"]
)
async def test_login_refuses_wrong_credentials_the_same_way(client: httpx2.AsyncClient, email: str, password: str) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    client.cookies.clear()

    assert_error(await _log_in(client, email, password), 401, "invalid_credentials")


async def test_login_is_blocked_after_too_many_attempts_even_with_the_right_password(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    for _ in range(MAX_ATTEMPTS_PER_EMAIL_AND_IP):
        await _log_in(client, EMAIL, "the wrong password")

    response = await _log_in(client, EMAIL, PASSWORD)

    assert_error(response, 429, "too_many_attempts")
    assert 0 < int(response.headers["Retry-After"]) <= ATTEMPT_WINDOW_SECONDS


@pytest.mark.parametrize(
    "login",
    [
        ForwardedLogin(sender="127.0.0.1", forwarded_for="6.6.6.6, 203.0.113.9", counted_client="203.0.113.9"),
        ForwardedLogin(sender="198.51.100.7", forwarded_for="203.0.113.9", counted_client="198.51.100.7"),
        ForwardedLogin(
            sender="127.0.0.1", forwarded_for="203.0.113.9, 10.0.0.5", counted_client="203.0.113.9", trusted_proxies="127.0.0.1,10.0.0.0/8"
        ),
        ForwardedLogin(sender="127.0.0.1", forwarded_for=FAKE_EMAIL, counted_client=UNKNOWN_CLIENT_IP),
        ForwardedLogin(sender="127.0.0.1", forwarded_for=f"2001:db8::1%{FAKE_EMAIL}", counted_client=UNKNOWN_CLIENT_IP),
    ],
    ids=["trusted-sender", "untrusted-sender", "chain-of-proxies", "not-an-ip", "ipv6-with-a-scope"],
)
@pytest.mark.usefixtures("client")
async def test_logins_count_against_the_visitors_ip(
    api: FastAPI, valkey_client: Redis, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], login: ForwardedLogin
) -> None:
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    if login.trusted_proxies is not None:
        monkeypatch.setenv("FORWARDED_ALLOW_IPS", login.trusted_proxies)

    async with _client_behind_uvicorn(api, sender=login.sender) as proxied_client:
        proxied_client.headers["X-Forwarded-For"] = login.forwarded_for
        assert_error(await _log_in(proxied_client, EMAIL, PASSWORD), 401, "invalid_credentials")

    assert await valkey_client.keys("login_attempts:ip:*") == [f"login_attempts:ip:{login.counted_client}"]
    assert FAKE_EMAIL not in capsys.readouterr().err


async def test_logins_while_postgres_is_unreachable_count_no_attempts(open_client_with: OpenClient, valkey_client: Redis) -> None:
    client = await open_client_with(database_url=UNREACHABLE_DATABASE_URL)

    assert_error(await _log_in(client, EMAIL, PASSWORD), 503, "service_unavailable")

    email_hash = hashlib.sha256(EMAIL.encode()).hexdigest()
    login_keys = [
        f"login_attempts:ip:{TEST_CLIENT_IP}",
        f"login_attempts:email_and_ip:{email_hash}:{TEST_CLIENT_IP}",
        f"login_attempts:email:{email_hash}",
    ]
    assert [await valkey_client.get(key) for key in login_keys] == ["0", "0", "0"]


async def test_logins_refused_while_hashing_is_busy_never_lock_the_user_out(
    client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    client.cookies.clear()

    async def hashing_busy(_password: str, _stored_hash: str | None) -> bool:
        raise AppError(CoreError.SERVICE_UNAVAILABLE)

    with monkeypatch.context() as busy_hashing:
        busy_hashing.setattr(service, "password_matches", hashing_busy)
        for _ in range(MAX_ATTEMPTS_PER_EMAIL_AND_IP + 1):
            assert_error(await _log_in(client, EMAIL, PASSWORD), 503, "service_unavailable")

    assert (await _log_in(client, EMAIL, PASSWORD)).status_code == 200


async def test_me_without_a_valid_session_is_not_authenticated(client: httpx2.AsyncClient) -> None:
    assert_error(await client.get("/auth/me"), 401, "not_authenticated")
    client.cookies.set(SESSION_COOKIE_NAME, "never-issued")
    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_a_session_whose_user_no_longer_exists_is_not_authenticated(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    client.cookies.set(SESSION_COOKIE_NAME, await create_login_session(valkey_client, MISSING_USER_ID))

    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_me_is_never_cached(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)

    assert (await client.get("/auth/me")).headers["cache-control"] == "no-store"


async def test_an_expired_session_is_not_authenticated(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    await _sign_up(client, EMAIL, PASSWORD)

    for session_key in await valkey_client.keys("session:*"):
        await valkey_client.delete(session_key)

    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_logout_ends_the_session_and_works_twice(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    session_token = client.cookies[SESSION_COOKIE_NAME]

    first_logout = await client.post("/auth/logout", headers=ORIGIN_HEADERS)
    client.cookies.set(SESSION_COOKIE_NAME, session_token)
    second_logout = await client.post("/auth/logout", headers=ORIGIN_HEADERS)

    assert [first_logout.status_code, second_logout.status_code] == [204, 204]
    assert "Max-Age=0" in first_logout.headers["set-cookie"]
    client.cookies.set(SESSION_COOKIE_NAME, session_token)
    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_logout_all_ends_every_session_of_the_user(client: httpx2.AsyncClient) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    first_token = client.cookies[SESSION_COOKIE_NAME]
    client.cookies.clear()
    await _log_in(client, EMAIL, PASSWORD)

    response = await client.post("/auth/logout-all", headers=ORIGIN_HEADERS)

    assert response.status_code == 204
    client.cookies.set(SESSION_COOKIE_NAME, first_token)
    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_logging_in_again_ends_the_previous_session(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    """The browser's cookie is replaced, so nothing else could ever end the previous session."""
    user_id = (await _sign_up(client, EMAIL, PASSWORD)).json()["id"]
    signup_token = client.cookies[SESSION_COOKIE_NAME]

    await _log_in(client, EMAIL, PASSWORD)

    assert (await client.get("/auth/me")).status_code == 200
    assert await valkey_client.zcard(f"user:{user_id}:sessions") == 1
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, signup_token)
    assert_error(await client.get("/auth/me"), 401, "not_authenticated")


async def test_switching_accounts_ends_the_other_accounts_session(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    """Signing up or logging in as someone else removes the old session from its own user's index."""
    first_user_id = (await _sign_up(client, EMAIL, PASSWORD)).json()["id"]
    first_token = client.cookies[SESSION_COOKIE_NAME]

    second_user_id = (await _sign_up(client, OTHER_EMAIL, PASSWORD)).json()["id"]
    second_token = client.cookies[SESSION_COOKIE_NAME]
    await _log_in(client, EMAIL, PASSWORD)

    assert await find_login_session_user_id(valkey_client, first_token) is None
    assert await find_login_session_user_id(valkey_client, second_token) is None
    assert await valkey_client.zcard(f"user:{first_user_id}:sessions") == 1
    assert await valkey_client.zcard(f"user:{second_user_id}:sessions") == 0


@pytest.mark.parametrize(
    "refused_attempt",
    [lambda client: _log_in(client, EMAIL, "a wrong password"), lambda client: _sign_up(client, EMAIL, PASSWORD)],
    ids=["failed login", "taken email"],
)
async def test_a_refused_login_or_signup_keeps_the_current_session(
    client: httpx2.AsyncClient, refused_attempt: Callable[[httpx2.AsyncClient], Awaitable[httpx2.Response]]
) -> None:
    await _sign_up(client, EMAIL, PASSWORD)

    assert (await refused_attempt(client)).status_code in {401, 409}

    assert (await client.get("/auth/me")).status_code == 200


async def test_logging_in_again_at_the_session_limit_keeps_every_other_session(client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    """The browser's old session is ended before the new one is created, so no other device is logged out to make room."""
    user_id = (await _sign_up(client, EMAIL, PASSWORD)).json()["id"]
    other_device_tokens = [client.cookies[SESSION_COOKIE_NAME]]
    other_device_tokens += [await create_login_session(valkey_client, user_id) for _ in range(MAX_SESSIONS_PER_USER - 2)]
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, await create_login_session(valkey_client, user_id))

    await _log_in(client, EMAIL, PASSWORD)

    assert await valkey_client.zcard(f"user:{user_id}:sessions") == MAX_SESSIONS_PER_USER
    for other_device_token in other_device_tokens:
        assert await find_login_session_user_id(valkey_client, other_device_token) == user_id


async def test_signup_leaves_no_user_behind_when_valkey_fails_ending_the_previous_session(
    client: httpx2.AsyncClient, database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The previous session is ended before the commit, so a Valkey failure there can't leave the account saved."""
    await _sign_up(client, EMAIL, PASSWORD)

    async def fail_like_a_valkey_outage(*_args: object) -> None:
        raise ValkeyConnectionError

    monkeypatch.setattr(service, "delete_login_session", fail_like_a_valkey_outage)
    signup_response = await _sign_up(client, OTHER_EMAIL, PASSWORD)

    assert_error(signup_response, 503, "service_unavailable")
    assert await database_session.scalar(select(User.id).where(User.email == OTHER_EMAIL)) is None


async def test_signup_leaves_no_user_behind_when_valkey_fails_creating_the_session(
    client: httpx2.AsyncClient, database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last Valkey step comes after the insert: the commit waits for it, so a failure there saves no account."""

    async def fail_like_a_valkey_outage(*_args: object) -> str:
        raise ValkeyConnectionError

    monkeypatch.setattr(service, "create_login_session", fail_like_a_valkey_outage)
    signup_response = await _sign_up(client, EMAIL, PASSWORD)

    assert_error(signup_response, 503, "service_unavailable")
    assert await database_session.scalar(select(User.id).where(User.email == EMAIL)) is None


async def test_over_https_the_session_cookie_has_the_host_prefix(
    client: httpx2.AsyncClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The test client speaks plain HTTP and never sends a `Secure` cookie back, so the cookie is sent by hand."""
    monkeypatch.setattr(settings, "session_cookie_secure", True)

    signup_response = await _sign_up(client, EMAIL, PASSWORD)

    assert signup_response.headers["set-cookie"].startswith(f"{SECURE_COOKIE_NAME_BROWSERS_ENFORCE}=")
    session_token = signup_response.cookies[SECURE_SESSION_COOKIE_NAME]
    me_response = await client.get("/auth/me", headers={"Cookie": f"{SECURE_SESSION_COOKIE_NAME}={session_token}"})
    assert me_response.status_code == 200
    assert_error(await client.get("/auth/me", headers={"Cookie": f"{SESSION_COOKIE_NAME}={session_token}"}), 401, "not_authenticated")


async def test_the_login_check_leaves_the_routes_session_untouched_and_is_never_cached(client: httpx2.AsyncClient) -> None:
    """The user lookup uses a session of its own, so it opens no transaction a slow route would then hold; and one
    user's page must never be cached for the next."""
    await _sign_up(client, EMAIL, PASSWORD)

    response = await client.get("/_test/logged-in-transaction")

    assert response.json() == {"in_transaction": False}
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    ("path", "method", "error_statuses"),
    [
        ("/auth/signup", "post", {"403", "409", "422", "429", "503"}),
        ("/auth/login", "post", {"401", "403", "422", "429", "503"}),
        ("/auth/logout", "post", {"403", "503"}),
        ("/auth/logout-all", "post", {"401", "403", "503"}),
        ("/auth/me", "get", {"401", "503"}),
    ],
)
async def test_the_api_docs_show_the_real_error_shape(api: FastAPI, path: str, method: str, error_statuses: set[str]) -> None:
    documented_responses = api.openapi()["paths"][path][method]["responses"]

    documented_errors = {status: entry for status, entry in documented_responses.items() if status.startswith(("4", "5"))}
    assert set(documented_errors) == error_statuses | API_WIDE_ERROR_STATUSES
    json_errors = {status: entry for status, entry in documented_errors.items() if status != PLAIN_TEXT_ERROR_STATUS}
    for entry in json_errors.values():
        assert entry["content"]["application/json"]["schema"] == {"$ref": "#/components/schemas/ErrorBody"}
    assert documented_errors[PLAIN_TEXT_ERROR_STATUS]["content"] == {"text/plain": {"schema": {"type": "string"}}}


async def test_logout_all_needs_a_login(client: httpx2.AsyncClient) -> None:
    assert_error(await client.post("/auth/logout-all", headers=ORIGIN_HEADERS), 401, "not_authenticated")


async def test_admin_routes_refuse_viewers_and_accept_admins(client: httpx2.AsyncClient, database_session: AsyncSession) -> None:
    await _sign_up(client, EMAIL, PASSWORD)
    assert_error(await client.get("/_test/admin"), 403, "forbidden")

    admin = await create_user(database_session, email="admin@example.com", password_hash=await hash_password(PASSWORD), role=Role.ADMIN)
    await _log_in(client, "admin@example.com", PASSWORD)

    assert (await client.get("/_test/admin")).json() == {"admin_id": admin.id}


async def test_auth_answers_503_and_keeps_the_cookie_when_valkey_is_down(open_client_with: OpenClient) -> None:
    """An outage is never treated as "logged out": the cookie stays, so the session works again when Valkey is back."""
    valkey_down_client = await open_client_with(valkey_url=UNREACHABLE_VALKEY_URL)
    valkey_down_client.cookies.set(SESSION_COOKIE_NAME, "a-session-token")

    me_response = await valkey_down_client.get("/auth/me")
    login_response = await _log_in(valkey_down_client, EMAIL, PASSWORD)
    logout_response = await valkey_down_client.post("/auth/logout", headers=ORIGIN_HEADERS)

    assert_error(me_response, 503, "service_unavailable")
    assert_error(login_response, 503, "service_unavailable")
    assert_error(logout_response, 503, "service_unavailable")
    assert "set-cookie" not in me_response.headers
    assert "set-cookie" not in logout_response.headers


async def test_signup_with_valkey_down_leaves_no_user_behind(open_client_with: OpenClient, database_engine: AsyncEngine) -> None:
    """This app commits for real (not in a test transaction), so a user left behind would really be saved."""
    email = "valkey-down@example.com"
    valkey_down_client = await open_client_with(valkey_url=UNREACHABLE_VALKEY_URL)
    try:
        assert_error(await _sign_up(valkey_down_client, email, PASSWORD), 503, "service_unavailable")

        async with database_engine.connect() as connection:
            assert await connection.scalar(select(User.id).where(User.email == email)) is None
    finally:
        async with database_engine.begin() as connection:
            await connection.execute(delete(User).where(User.email == email))


async def _sign_up(client: httpx2.AsyncClient, email: str, password: str) -> httpx2.Response:
    return await client.post("/auth/signup", json={"email": email, "password": password}, headers=ORIGIN_HEADERS)


async def _log_in(client: httpx2.AsyncClient, email: str, password: str) -> httpx2.Response:
    return await client.post("/auth/login", json={"email": email, "password": password}, headers=ORIGIN_HEADERS)


def _client_behind_uvicorn(api: FastAPI, *, sender: str) -> httpx2.AsyncClient:
    """A client at the address `sender`, going through the layers Uvicorn adds when it runs with no proxy flags."""
    uvicorn_config = Config(wrap_with_tracing(api), log_config=None)
    uvicorn_config.load()
    uvicorn_app = cast("ASGIApp", uvicorn_config.loaded_app)
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=uvicorn_app, client=(sender, 50_000)), base_url="http://test")
