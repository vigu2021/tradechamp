import importlib
from pathlib import Path

import httpx2
import pytest

import app
from app.core.errors import ErrorCode
from tests.helpers import (
    FAKE_CRASH_MESSAGE,
    FAKE_EMAIL,
    FAKE_NOT_AN_EMAIL,
    FAKE_PASSWORD,
    FAKE_SHORT_PASSWORD,
    ORIGIN_HEADERS,
    assert_error,
)

pytestmark = pytest.mark.anyio


async def test_unknown_route_returns_not_found(client: httpx2.AsyncClient) -> None:
    response = await client.get("/no-such-route")

    assert_error(response, 404, "not_found")


async def test_wrong_method_returns_method_not_allowed_with_allow_header(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.put("/health", headers=ORIGIN_HEADERS)

    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "GET"


async def test_unmapped_http_error_keeps_status_and_headers_but_hides_detail(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get("/_test/teapot")

    assert_error(response, 418, "http_error")
    assert response.headers["Retry-After"] == "5"
    assert FAKE_CRASH_MESSAGE not in response.text


async def test_malformed_json_returns_bad_request(client: httpx2.AsyncClient) -> None:
    response = await client.post(
        "/_test/echo",
        content='{"email": ',
        headers={**ORIGIN_HEADERS, "Content-Type": "application/json"},
    )

    assert_error(response, 400, "bad_request")


async def test_validation_error_lists_fields_without_their_values(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.post(
        "/_test/echo",
        json={"email": FAKE_EMAIL, "password": FAKE_SHORT_PASSWORD},
        headers=ORIGIN_HEADERS,
    )

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["password"]
    assert FAKE_SHORT_PASSWORD not in response.text
    assert FAKE_EMAIL not in response.text


async def test_nested_body_field_is_named_by_its_path(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.post(
        "/_test/order",
        json={"items": [{"quantity": 2}, {"quantity": 0}]},
        headers=ORIGIN_HEADERS,
    )

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["items.1.quantity"]


async def test_query_parameter_is_named_by_itself(client: httpx2.AsyncClient) -> None:
    response = await client.get("/_test/page", params={"limit": 500})

    error_object = assert_error(response, 422, "validation_error")
    assert [field["field"] for field in error_object["fields"]] == ["limit"]


async def test_custom_validator_message_is_replaced(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.post(
        "/_test/echo",
        json={"email": FAKE_NOT_AN_EMAIL, "password": FAKE_PASSWORD},
        headers=ORIGIN_HEADERS,
    )

    error_object = assert_error(response, 422, "validation_error")
    assert error_object["fields"] == [{"field": "email", "message": "Invalid value."}]
    assert FAKE_NOT_AN_EMAIL not in response.text


async def test_app_error_uses_its_code_and_default_message(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get("/_test/app-error")

    error_object = assert_error(response, 404, "not_found")
    assert error_object["message"] == "Not found."
    assert "fields" not in error_object


async def test_unexpected_error_returns_internal_error_without_details(
    client: httpx2.AsyncClient,
) -> None:
    response = await client.get("/_test/crash")

    error_object = assert_error(response, 500, "internal_error")
    assert error_object["message"] == "Something went wrong."
    assert FAKE_CRASH_MESSAGE not in response.text


def test_error_codes_are_unique_across_features() -> None:
    _import_every_feature_errors_module()

    codes = [
        member.code
        for feature_errors in ErrorCode.__subclasses__()
        for member in feature_errors.__members__.values()
    ]

    assert len(codes) == len(set(codes))


def _import_every_feature_errors_module() -> None:
    """Import each `app/<feature>/errors.py`, so features no test touched are checked too."""
    app_folder = Path(app.__path__[0])
    for errors_file in app_folder.glob("*/errors.py"):
        importlib.import_module(f"app.{errors_file.parent.name}.errors")
