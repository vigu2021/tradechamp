import json
import logging

import httpx2
import pytest

from app.core.config import LogFormat
from app.core.logging import configure_logging
from tests.helpers import (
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

SECRET_HEADERS = {**ORIGIN_HEADERS, "Cookie": f"tradechamp_session={FAKE_SESSION_TOKEN}"}


@pytest.mark.parametrize("log_format", list(LogFormat))
async def test_logs_never_contain_secrets(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str], log_format: LogFormat) -> None:
    configure_logging(log_format, "DEBUG")

    await _trigger_every_kind_of_failure(client)
    _log_a_library_exception()

    output = capsys.readouterr().err
    assert "unhandled_exception" in output
    assert "library_exception" in output
    for secret in FAKE_SECRETS:
        assert secret not in output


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


async def test_auth_events_and_the_access_line_carry_the_user_id(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    signup_response = await client.post("/auth/signup", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS)
    await client.get("/auth/me")

    user_id = signup_response.json()["id"]
    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    signup_line = next(log_line for log_line in log_lines if log_line["event"] == "signup")
    me_access_line = next(log_line for log_line in log_lines if log_line.get("route") == "/auth/me")
    assert signup_line["user_id"] == user_id
    assert signup_line["ip"] == "127.0.0.1"
    assert me_access_line["user_id"] == user_id


def test_log_level_also_applies_to_uvicorn_loggers(capsys: pytest.CaptureFixture[str]) -> None:
    uvicorn_error_logger = logging.getLogger("uvicorn.error")
    uvicorn_error_logger.setLevel(logging.INFO)
    configure_logging(LogFormat.JSON, "ERROR")

    uvicorn_error_logger.info("hidden_info_line")
    uvicorn_error_logger.error("shown_error_line")

    output = capsys.readouterr().err
    assert "hidden_info_line" not in output
    assert "shown_error_line" in output


async def _trigger_every_kind_of_failure(client: httpx2.AsyncClient) -> None:
    """Send one request down each failure path, each full of fake secrets, and check it got there."""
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
    ]
    assert [response.status_code for response in responses] == [422, 422, 400, 500, 404, 201, 409, 401, 401]


def _log_a_library_exception() -> None:
    """Log an exception the way Uvicorn and other libraries do, through standard logging."""
    logging.getLogger("uvicorn.error").error("library_exception", exc_info=RuntimeError(FAKE_CRASH_MESSAGE))
