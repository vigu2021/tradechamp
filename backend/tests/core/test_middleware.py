import json
import re

import anyio
import httpx2
import pytest

from app.core.config import LogFormat
from app.core.logging import configure_logging
from tests.helpers import (
    FAKE_EMAIL,
    FAKE_PASSWORD,
    ORIGIN_HEADERS,
    WEB_ORIGIN,
    assert_error,
)

pytestmark = pytest.mark.anyio

VALID_CREDENTIALS = {"email": FAKE_EMAIL, "password": FAKE_PASSWORD}


async def test_request_id_is_generated_and_doubles_as_correlation_id(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get("/health")

    request_id = response.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert response.headers["X-Correlation-ID"] == request_id


@pytest.mark.parametrize("good_id", ["action-123", "x" * 64])
async def test_valid_correlation_id_is_reused(
    client: httpx2.AsyncClient, good_id: str
) -> None:
    response = await client.get("/health", headers={"X-Correlation-ID": good_id})

    assert response.headers["X-Correlation-ID"] == good_id


@pytest.mark.parametrize("bad_id", ["has spaces", "semi;colon", "x" * 65])
async def test_malformed_correlation_id_is_replaced(
    client: httpx2.AsyncClient, bad_id: str
) -> None:
    response = await client.get("/no-such-route", headers={"X-Correlation-ID": bad_id})

    error_object = assert_error(response, 404, "not_found")
    assert error_object["correlation_id"] == error_object["request_id"]


async def test_concurrent_requests_keep_their_own_ids_in_responses_and_logs(
    client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    responses_by_correlation_id: dict[str, httpx2.Response] = {}

    async def fetch(correlation_id: str) -> None:
        responses_by_correlation_id[correlation_id] = await client.get(
            "/_test/crash", headers={"X-Correlation-ID": correlation_id}
        )

    async with anyio.create_task_group() as task_group:
        for index in range(20):
            task_group.start_soon(fetch, f"action-{index}")

    for correlation_id, response in responses_by_correlation_id.items():
        error_object = assert_error(response, 500, "internal_error")
        assert error_object["correlation_id"] == correlation_id
    log_lines = [
        json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()
    ]
    assert len(log_lines) == 40
    for log_line in log_lines:
        response = responses_by_correlation_id[log_line["correlation_id"]]
        assert log_line["request_id"] == response.headers["X-Request-ID"]


async def test_crash_after_response_started_is_not_swallowed(
    client: httpx2.AsyncClient,
) -> None:
    with pytest.raises(RuntimeError):
        await client.get("/_test/crash-mid-stream")


async def test_post_from_web_origin_is_allowed(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/_test/echo", json=VALID_CREDENTIALS, headers=ORIGIN_HEADERS
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "origin_headers",
    [
        {},
        {"Origin": "null"},
        {"Origin": "https://evil.example"},
        {"Origin": "http://localhost:3001"},
    ],
    ids=["missing", "null", "foreign", "other-port"],
)
async def test_post_from_other_origins_is_rejected(
    client: httpx2.AsyncClient, origin_headers: dict[str, str]
) -> None:
    response = await client.post(
        "/_test/echo", json=VALID_CREDENTIALS, headers=origin_headers
    )

    assert_error(response, 403, "origin_not_allowed")


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
async def test_other_state_changing_methods_from_no_origin_are_rejected(
    client: httpx2.AsyncClient, method: str
) -> None:
    response = await client.request(method, "/_test/echo")

    assert_error(response, 403, "origin_not_allowed")


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
async def test_safe_methods_skip_the_origin_check(
    client: httpx2.AsyncClient, method: str
) -> None:
    response = await client.request(method, "/health")

    assert response.status_code != 403


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_preflight_from_web_origin_is_allowed_without_cookies(
    client: httpx2.AsyncClient, method: str
) -> None:
    response = await client.options(
        "/_test/echo",
        headers={
            "Origin": WEB_ORIGIN,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "content-type,x-correlation-id",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == WEB_ORIGIN
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


async def test_preflight_from_foreign_origin_is_rejected_but_still_traced(
    client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.options(
        "/_test/echo",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 400
    assert response.text == "Disallowed CORS origin"
    assert "Access-Control-Allow-Origin" not in response.headers
    access_line = json.loads(capsys.readouterr().err)
    assert access_line["event"] == "request"
    assert access_line["status"] == 400
    assert access_line["request_id"] == response.headers["X-Request-ID"]


async def test_server_errors_carry_cors_and_tracing_headers(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get("/_test/crash", headers=ORIGIN_HEADERS)

    assert_error(response, 500, "internal_error")
    assert response.headers["Access-Control-Allow-Origin"] == WEB_ORIGIN
    exposed = response.headers["Access-Control-Expose-Headers"].lower()
    assert "x-request-id" in exposed
    assert "x-correlation-id" in exposed
