import hashlib
import json
import logging
from collections import Counter
from typing import Final

import httpx2
import pytest
import structlog
from redis.asyncio import Redis
from starlette.datastructures import Headers, QueryParams

from app.auth.dependencies import SESSION_COOKIE_NAME
from app.auth.rate_limit import MAX_ATTEMPTS_PER_EMAIL_AND_IP, MAX_SIGNUPS_PER_IP
from app.auth.schemas import SignupRequest
from app.auth.service import Browser
from app.core.config import LogFormat
from app.core.logging import configure_logging
from tests.support.helpers import (
    FAKE_CRASH_MESSAGE,
    FAKE_EMAIL,
    FAKE_NOT_AN_EMAIL,
    FAKE_PASSWORD,
    FAKE_SECRETS,
    FAKE_SESSION_TOKEN,
    FAKE_SHORT_PASSWORD,
    ORIGIN_HEADERS,
)

pytestmark = pytest.mark.anyio

SECRET_HEADERS: Final = {**ORIGIN_HEADERS, "Cookie": f"tradechamp_session={FAKE_SESSION_TOKEN}"}
# Two logouts: the explicit one, and the signup session the login replaces.
EXPECTED_AUTH_EVENTS: Final = Counter(
    {"signup": 1, "login": 1, "logout": 2, "login_failed": MAX_ATTEMPTS_PER_EMAIL_AND_IP, "login_blocked": 1}
)


@pytest.mark.parametrize("log_format", list(LogFormat))
async def test_logs_never_contain_secrets(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str], log_format: LogFormat) -> None:
    configure_logging(log_format, "DEBUG")

    issued_session_tokens = await _trigger_every_kind_of_auth_path(client)
    _log_a_library_exception()
    _log_our_own_exception_with_exc_info_true()

    output = capsys.readouterr().err
    assert "unhandled_exception" in output
    assert "library_exception" in output
    assert "own_exception" in output
    issued_token_hashes = [hashlib.sha256(session_token.encode()).hexdigest() for session_token in issued_session_tokens]
    for secret in (*FAKE_SECRETS, *issued_session_tokens, *issued_token_hashes):
        assert secret not in output


@pytest.mark.parametrize("log_format", list(LogFormat))
@pytest.mark.parametrize(
    "fields",
    [
        {"email": FAKE_EMAIL},
        {"new_password": FAKE_PASSWORD},
        {"accessToken": FAKE_SESSION_TOKEN},
        {"api_key": FAKE_SESSION_TOKEN},
        {"binance_key": FAKE_SESSION_TOKEN},
        {"webhook_url": f"https://example.com/{FAKE_SESSION_TOKEN}"},
        {"database_url": f"postgresql://user:{FAKE_PASSWORD}@localhost/x"},
        {"token": 123456},
        {"headers": {"Set-Cookie": FAKE_SESSION_TOKEN}},
        {"headers": Headers({"Cookie": FAKE_SESSION_TOKEN})},
        {"params": QueryParams({"listenKey": FAKE_SESSION_TOKEN})},
        {"attempts": [{"account": {"password": FAKE_PASSWORD}}]},
        {"signup": SignupRequest(email=FAKE_EMAIL, password=FAKE_PASSWORD)},
        {"browser": Browser(ip="203.0.113.7", session_token=FAKE_SESSION_TOKEN)},
    ],
    ids=[
        "email",
        "password",
        "camel-case",
        "api-key",
        "exchange-key",
        "webhook",
        "database-url",
        "number",
        "nested-header",
        "request-headers",
        "query-params",
        "list",
        "request-model",
        "dataclass",
    ],
)
def test_private_fields_are_hidden(capsys: pytest.CaptureFixture[str], log_format: LogFormat, fields: dict[str, object]) -> None:
    configure_logging(log_format, "INFO")

    structlog.get_logger().info("something_happened", **fields)

    output = capsys.readouterr().err
    assert "[hidden]" in output
    for secret in (*FAKE_SECRETS, "123456"):
        assert secret not in output


def test_other_fields_are_logged_as_they_are(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    fields = {"user_id": 42, "full_counter": "email_and_ip", "symbol": "BTCUSDT", "prices": [1, 2.5], "limits": {"per_ip": 20}}
    counts_and_flags = {"body_size": 512, "token_count": 52, "emails_queued": 3, "email_sent": True}

    structlog.get_logger().info("something_happened", **fields, **counts_and_flags)

    log_line = json.loads(capsys.readouterr().err)
    assert log_line.items() >= {**fields, **counts_and_flags}.items()


def test_a_value_that_contains_itself_is_still_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    state: dict[str, object] = {"symbol": "BTCUSDT"}
    state["self"] = state

    structlog.get_logger().info("something_happened", state=state)

    assert json.loads(capsys.readouterr().err)["state"]["symbol"] == "BTCUSDT"


async def test_access_line_carries_the_route_and_tracing_ids(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.get("/_test/crash", headers={"X-Correlation-ID": "action-42"})

    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    access_line = next(log_line for log_line in log_lines if log_line["event"] == "request")
    crash_line = next(log_line for log_line in log_lines if log_line["event"] == "unhandled_exception")
    assert access_line["status"] == 500
    assert access_line["route"] == "/_test/crash"
    assert access_line["request_id"] == response.headers["X-Request-ID"]
    assert access_line["correlation_id"] == "action-42"
    assert crash_line["request_id"] == response.headers["X-Request-ID"]
    assert crash_line["exception_type"] == "RuntimeError"


@pytest.mark.parametrize(
    ("path", "expected_fields"),
    [
        (
            "/_test/postgres-cancelled-query",
            {"exception_type": "OperationalError", "exception_causes": ["QueryCanceled"], "sqlstate": "57014"},
        ),
        ("/_test/postgres-division-by-zero", {"exception_type": "DataError", "exception_causes": ["DivisionByZero"], "sqlstate": "22012"}),
    ],
    ids=["cancelled query", "division by zero"],
)
async def test_a_postgres_error_is_logged_with_its_code_and_cause_types(
    client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str], path: str, expected_fields: dict[str, object]
) -> None:
    """Codes and class names tell a deadlock from a timeout, without any message text that could hold values."""
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.get(path)

    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    error_line = next(log_line for log_line in log_lines if log_line["event"] == "unhandled_exception")
    assert response.status_code == 500
    assert {field: error_line[field] for field in expected_fields} == expected_fields
    assert "statement timeout" not in json.dumps(error_line)
    assert "division by zero" not in json.dumps(error_line)


async def test_auth_events_and_the_access_line_carry_the_user_id(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    signup_response = await client.post("/auth/signup", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS)
    await client.get("/auth/me")
    await client.post("/auth/login", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS)
    await client.post("/auth/logout", headers=ORIGIN_HEADERS)
    for _ in range(MAX_ATTEMPTS_PER_EMAIL_AND_IP + 1):
        await client.post("/auth/login", json={"email": FAKE_EMAIL, "password": f"wrong-{FAKE_PASSWORD}"}, headers=ORIGIN_HEADERS)

    user_id = signup_response.json()["id"]
    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    events = [log_line for log_line in log_lines if log_line["event"] != "request"]
    access_lines = {log_line["route"]: log_line for log_line in log_lines if log_line["event"] == "request" and log_line["status"] < 400}
    assert Counter(event["event"] for event in events) == EXPECTED_AUTH_EVENTS
    for event in events:
        assert event["ip"] == "127.0.0.1"
        assert event["event"] == "login_blocked" or event["user_id"] == user_id
    for route in ("/auth/signup", "/auth/me", "/auth/login", "/auth/logout"):
        assert access_lines[route]["user_id"] == user_id


async def test_blocked_attempts_log_their_wait_and_never_the_email(
    client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str], valkey_client: Redis
) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    credentials = {"email": FAKE_EMAIL, "password": FAKE_PASSWORD}
    await valkey_client.set("signup_attempts:ip:127.0.0.1", MAX_SIGNUPS_PER_IP, ex=600)

    for _ in range(MAX_ATTEMPTS_PER_EMAIL_AND_IP + 1):
        login_response = await client.post("/auth/login", json=credentials, headers=ORIGIN_HEADERS)
    signup_response = await client.post("/auth/signup", json=credentials, headers=ORIGIN_HEADERS)

    output = capsys.readouterr().err
    events = {log_line["event"]: log_line for log_line in map(json.loads, output.splitlines())}
    assert events["login_blocked"]["full_counter"] == "email_and_ip"
    assert events["login_blocked"]["retry_after_seconds"] == int(login_response.headers["Retry-After"])
    assert events["signup_blocked"]["retry_after_seconds"] == int(signup_response.headers["Retry-After"])
    assert FAKE_EMAIL not in output


async def test_a_logout_that_ends_no_session_logs_no_event(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    without_cookie = await client.post("/auth/logout", headers=ORIGIN_HEADERS)
    with_dead_cookie = await client.post("/auth/logout", headers=SECRET_HEADERS)

    events = [json.loads(log_line)["event"] for log_line in capsys.readouterr().err.splitlines()]
    assert (without_cookie.status_code, with_dead_cookie.status_code) == (204, 204)
    assert set(events) == {"request"}


def test_log_level_also_applies_to_uvicorn_loggers(capsys: pytest.CaptureFixture[str]) -> None:
    uvicorn_error_logger = logging.getLogger("uvicorn.error")
    uvicorn_error_logger.setLevel(logging.INFO)
    configure_logging(LogFormat.JSON, "ERROR")

    uvicorn_error_logger.info("hidden_info_line")
    uvicorn_error_logger.error("shown_error_line")

    output = capsys.readouterr().err
    assert "hidden_info_line" not in output
    assert "shown_error_line" in output


@pytest.mark.parametrize("logger_name", ["uvicorn.error", "websockets.client"])
def test_websocket_headers_are_not_logged(capsys: pytest.CaptureFixture[str], logger_name: str) -> None:
    """Both log every header and message of a websocket, but only at DEBUG."""
    configure_logging(LogFormat.JSON, "DEBUG")

    logging.getLogger(logger_name).debug("< cookie: tradechamp_session=%s", FAKE_SESSION_TOKEN)
    logging.getLogger(logger_name).info("shown_info_line")

    output = capsys.readouterr().err
    assert FAKE_SESSION_TOKEN not in output
    assert "shown_info_line" in output


async def test_urls_we_request_are_not_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.TEXT, "DEBUG")
    transport = httpx2.MockTransport(lambda _request: httpx2.Response(200))

    async with httpx2.AsyncClient(transport=transport) as http_client:
        await http_client.get("https://example.com", params={"signature": FAKE_SESSION_TOKEN})

    assert capsys.readouterr().err == ""


def test_an_exception_chain_that_points_back_at_itself_lists_each_cause_once(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    outer_error = RuntimeError()
    inner_error = ValueError()
    outer_error.__cause__ = inner_error
    inner_error.__cause__ = outer_error

    structlog.get_logger().error("cyclic_exception", exc_info=outer_error)

    error_line = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert error_line["exception_type"] == "RuntimeError"
    assert error_line["exception_causes"] == ["ValueError"]


def test_a_cycle_among_the_causes_lists_each_cause_once(capsys: pytest.CaptureFixture[str]) -> None:
    """The loop skips the logged exception itself, so this needs every cause remembered, not just the first."""
    configure_logging(LogFormat.JSON, "INFO")
    outer_error = RuntimeError()
    middle_error = ValueError()
    inner_error = TypeError()
    outer_error.__cause__ = middle_error
    middle_error.__cause__ = inner_error
    inner_error.__cause__ = middle_error

    structlog.get_logger().error("cyclic_exception", exc_info=outer_error)

    error_line = json.loads(capsys.readouterr().err.splitlines()[-1])
    assert error_line["exception_causes"] == ["ValueError", "TypeError"]


async def _trigger_every_kind_of_auth_path(client: httpx2.AsyncClient) -> list[str]:
    """Send one request down each failure path, each full of fake secrets, then log in and out, and check each got there.

    Returns the session tokens the signup and the login issued: real secrets that must not be logged either.
    """
    responses = [
        await client.post("/_test/echo", json={"email": FAKE_EMAIL, "password": FAKE_SHORT_PASSWORD}, headers=SECRET_HEADERS),
        await client.post("/_test/echo", json={"email": FAKE_NOT_AN_EMAIL, "password": FAKE_PASSWORD}, headers=SECRET_HEADERS),
        await client.post(
            "/_test/echo",
            content=f'{{"email": "{FAKE_EMAIL}", "password": "{FAKE_PASSWORD}"',
            headers={**SECRET_HEADERS, "Content-Type": "application/json"},
        ),
        await client.get("/_test/crash", headers=SECRET_HEADERS),
        await client.get(f"/users/{FAKE_EMAIL}", headers=SECRET_HEADERS),
        await client.post("/auth/signup", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=SECRET_HEADERS),
        await client.post("/auth/signup", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=SECRET_HEADERS),
        await client.post("/auth/login", json={"email": FAKE_EMAIL, "password": f"wrong-{FAKE_PASSWORD}"}, headers=SECRET_HEADERS),
        await client.get("/auth/me", headers={"Cookie": f"tradechamp_session={FAKE_SESSION_TOKEN}"}),
        await client.post("/auth/login", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS),
        await client.post("/auth/logout", headers=ORIGIN_HEADERS),
    ]
    assert [response.status_code for response in responses] == [422, 422, 400, 500, 404, 201, 409, 401, 401, 200, 204]
    return [responses[5].cookies[SESSION_COOKIE_NAME], responses[9].cookies[SESSION_COOKIE_NAME]]


def _log_a_library_exception() -> None:
    """Log an exception the way libraries usually do: through standard logging, from inside `except`, with
    `exc_info=True` (what `logger.exception` sets), so the logging setup has to find the exception itself."""
    try:
        _crash()
    except RuntimeError:
        logging.getLogger("uvicorn.error").exception("library_exception")


def _log_our_own_exception_with_exc_info_true() -> None:
    """Our own code logging from inside `except` with `exc_info=True`: the logging setup finds the exception itself."""
    try:
        _crash()
    except RuntimeError:
        structlog.get_logger().error("own_exception", exc_info=True)


def _crash() -> None:
    raise RuntimeError(FAKE_CRASH_MESSAGE)
