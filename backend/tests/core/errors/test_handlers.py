import json

import httpx2
import pytest
from pydantic import SecretStr

from app.core.config import LogFormat
from app.core.logging import configure_logging
from tests.support.helpers import (
    FAKE_CRASH_MESSAGE,
    FAKE_EMAIL,
    FAKE_NOT_AN_EMAIL,
    FAKE_PASSWORD,
    FAKE_SHORT_PASSWORD,
    ORIGIN_HEADERS,
    UNREACHABLE_DATABASE_URL,
    UNREACHABLE_STORE_CREDENTIALS,
    UNREACHABLE_VALKEY_URL,
    OpenClient,
    assert_error,
)

pytestmark = pytest.mark.anyio


async def test_unknown_route_returns_not_found(client: httpx2.AsyncClient) -> None:
    response = await client.get("/no-such-route")

    assert_error(response, 404, "not_found")


async def test_wrong_method_returns_method_not_allowed_with_allow_header(client: httpx2.AsyncClient) -> None:
    response = await client.put("/health", headers=ORIGIN_HEADERS)

    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "GET"


async def test_unmapped_http_error_keeps_status_and_headers_but_hides_detail(client: httpx2.AsyncClient) -> None:
    response = await client.get("/_test/teapot")

    assert_error(response, 418, "http_error")
    assert response.headers["Retry-After"] == "5"
    assert FAKE_CRASH_MESSAGE not in response.text


async def test_malformed_json_returns_bad_request(client: httpx2.AsyncClient) -> None:
    response = await client.post("/_test/echo", content='{"email": ', headers={**ORIGIN_HEADERS, "Content-Type": "application/json"})

    assert_error(response, 400, "bad_request")


async def test_validation_error_lists_fields_without_their_values(client: httpx2.AsyncClient) -> None:
    response = await client.post("/_test/echo", json={"email": FAKE_EMAIL, "password": FAKE_SHORT_PASSWORD}, headers=ORIGIN_HEADERS)

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["password"]
    assert FAKE_SHORT_PASSWORD not in response.text
    assert FAKE_EMAIL not in response.text


async def test_nested_body_field_is_named_by_its_path(client: httpx2.AsyncClient) -> None:
    response = await client.post("/_test/order", json={"items": [{"quantity": 2}, {"quantity": 0}]}, headers=ORIGIN_HEADERS)

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["items.1.quantity"]


async def test_query_parameter_is_named_by_itself(client: httpx2.AsyncClient) -> None:
    response = await client.get("/_test/page", params={"limit": 500})

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["limit"]


async def test_custom_validator_message_is_replaced(client: httpx2.AsyncClient) -> None:
    response = await client.post("/_test/echo", json={"email": FAKE_NOT_AN_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS)

    error_object = assert_error(response, 422, "validation_error")
    assert error_object["fields"] == [{"field": "email", "message": "Invalid value."}]
    assert FAKE_NOT_AN_EMAIL not in response.text


async def test_app_error_uses_its_code_and_default_message(client: httpx2.AsyncClient) -> None:
    response = await client.get("/_test/app-error")

    error_object = assert_error(response, 404, "not_found")
    assert error_object["message"] == "Not found."
    assert "fields" not in error_object
    assert "Retry-After" not in response.headers


async def test_unexpected_error_returns_internal_error_without_details(client: httpx2.AsyncClient) -> None:
    response = await client.get("/_test/crash")

    error_object = assert_error(response, 500, "internal_error")
    assert error_object["message"] == "Something went wrong."
    assert FAKE_CRASH_MESSAGE not in response.text


@pytest.mark.parametrize(
    ("path", "setting_overrides", "store"),
    [
        ("/_test/postgres", {"database_url": UNREACHABLE_DATABASE_URL}, "postgres"),
        ("/_test/valkey", {"valkey_url": UNREACHABLE_VALKEY_URL}, "valkey"),
    ],
    ids=["postgres", "valkey"],
)
async def test_unreachable_store_returns_service_unavailable(
    open_client_with: OpenClient, capsys: pytest.CaptureFixture[str], path: str, setting_overrides: dict[str, SecretStr], store: str
) -> None:
    configure_logging(LogFormat.JSON, "INFO")
    client = await open_client_with(**setting_overrides)

    response = await client.get(path)

    assert_error(response, 503, "service_unavailable")
    output = capsys.readouterr().err
    log_lines = [json.loads(log_line) for log_line in output.splitlines()]
    warning = next(log_line for log_line in log_lines if log_line["event"] == "store_unavailable")
    assert warning["store"] == store
    assert UNREACHABLE_STORE_CREDENTIALS not in response.text
    assert UNREACHABLE_STORE_CREDENTIALS not in output


async def test_a_busy_connection_pool_returns_service_unavailable(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    """Every pooled connection stayed busy: our own overload, not a bug, so retrying shortly may work."""
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.get("/_test/postgres-pool-exhausted")

    assert_error(response, 503, "service_unavailable")
    log_lines = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    warning = next(log_line for log_line in log_lines if log_line["event"] == "store_unavailable")
    assert (warning["store"], warning["exception_type"]) == ("postgres", "TimeoutError")


async def test_postgres_query_error_is_a_bug_not_an_outage(client: httpx2.AsyncClient, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(LogFormat.JSON, "INFO")

    response = await client.get("/_test/postgres-cancelled-query")

    assert_error(response, 500, "internal_error")
    log_events = [json.loads(log_line)["event"] for log_line in capsys.readouterr().err.splitlines()]
    assert "unhandled_exception" in log_events
    assert "store_unavailable" not in log_events
