import json
import re
from typing import Final

import anyio
import httpx2
import pytest
from fastapi import FastAPI

from app.core.config import LogFormat
from app.core.logging import configure_logging
from app.main import wrap_with_tracing
from tests.support.helpers import FAKE_EMAIL, FAKE_PASSWORD, ORIGIN_HEADERS, WEB_ORIGIN, assert_error
from tests.support.websocket_client import open_websocket

pytestmark = pytest.mark.anyio

VALID_CREDENTIALS: Final = {"email": FAKE_EMAIL, "password": FAKE_PASSWORD}


async def test_request_id_is_generated_and_doubles_as_correlation_id(client: httpx2.AsyncClient) -> None:
    response = await client.get("/health")

    request_id = response.headers["X-Request-ID"]
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert response.headers["X-Correlation-ID"] == request_id


@pytest.mark.parametrize("good_id", ["action-123", "x" * 64])
async def test_valid_correlation_id_is_reused(client: httpx2.AsyncClient, good_id: str) -> None:
    response = await client.get("/health", headers={"X-Correlation-ID": good_id})

    assert response.headers["X-Correlation-ID"] == good_id


@pytest.mark.parametrize("bad_id", ["has spaces", "semi;colon", "x" * 65])
async def test_malformed_correlation_id_is_replaced(client: httpx2.AsyncClient, bad_id: str) -> None:
    response = await client.get("/no-such-route", headers={"X-Correlation-ID": bad_id})

    error_object = assert_error(response, 404, "not_found")
    assert error_object["correlation_id"] == error_object["request_id"]


async def test_concurrent_requests_keep_their_own_ids_in_responses_and_logs(
    client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    responses_by_correlation_id: dict[str, httpx2.Response] = {}

    async def fetch(correlation_id: str) -> None:
        responses_by_correlation_id[correlation_id] = await client.get("/_test/crash", headers={"X-Correlation-ID": correlation_id})

    async with anyio.create_task_group() as task_group:
        for index in range(20):
            task_group.start_soon(fetch, f"action-{index}")

    for correlation_id, response in responses_by_correlation_id.items():
        error_object = assert_error(response, 500, "internal_error")
        assert error_object["correlation_id"] == correlation_id
    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    assert len(log_lines) == 40
    for log_line in log_lines:
        response = responses_by_correlation_id[log_line["correlation_id"]]
        assert log_line["request_id"] == response.headers["X-Request-ID"]


async def test_crash_after_response_started_is_not_swallowed(client: httpx2.AsyncClient) -> None:
    with pytest.raises(RuntimeError):
        await client.get("/_test/crash-mid-stream")


async def test_post_from_web_origin_is_allowed(client: httpx2.AsyncClient) -> None:
    response = await client.post("/_test/echo", json=VALID_CREDENTIALS, headers=ORIGIN_HEADERS)

    assert response.status_code == 200


@pytest.mark.parametrize(
    "origin_headers",
    [{}, {"Origin": "null"}, {"Origin": "https://evil.example"}, {"Origin": "http://localhost:3001"}],
    ids=["missing", "null", "foreign", "other-port"],
)
async def test_post_from_other_origins_is_rejected(client: httpx2.AsyncClient, origin_headers: dict[str, str]) -> None:
    response = await client.post("/_test/echo", json=VALID_CREDENTIALS, headers=origin_headers)

    assert_error(response, 403, "origin_not_allowed")


@pytest.mark.parametrize("origin_headers", [{}, {"Origin": "null"}, {"Origin": "https://evil.example"}], ids=["missing", "null", "foreign"])
async def test_a_websocket_from_another_origin_is_refused_like_any_request(api: FastAPI, origin_headers: dict[str, str]) -> None:
    async with open_websocket(wrap_with_tracing(api), "/_test/websocket", headers=origin_headers) as connection:
        assert connection.refusal is not None
        assert_error(connection.refusal, 403, "origin_not_allowed")


async def test_a_websocket_from_the_web_origin_opens(api: FastAPI) -> None:
    async with open_websocket(wrap_with_tracing(api), "/_test/websocket") as connection:
        assert connection.refusal is None
        assert await connection.receive_text() == "hello"


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
async def test_other_state_changing_methods_from_no_origin_are_rejected(client: httpx2.AsyncClient, method: str) -> None:
    response = await client.request(method, "/_test/echo")

    assert_error(response, 403, "origin_not_allowed")


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
async def test_safe_methods_skip_the_origin_check(client: httpx2.AsyncClient, method: str) -> None:
    response = await client.request(method, "/health")

    assert response.status_code != 403


async def test_a_preflight_gets_no_cors_headers_but_is_traced(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    """The browser only calls its own site, so no other origin may read the API, not even the web app's own address."""
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.options("/_test/echo", headers={"Origin": WEB_ORIGIN, "Access-Control-Request-Method": "POST"})

    assert_error(response, 405, "method_not_allowed")
    assert not any(header.startswith("access-control-") for header in response.headers)
    access_line = json.loads(capsys.readouterr().err)
    assert (access_line["event"], access_line["status"]) == ("request", 405)
