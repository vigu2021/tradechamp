"""Shared test values and assertions."""

from typing import Any

import httpx2
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import Settings

WEB_ORIGIN = "http://localhost:3000"
ORIGIN_HEADERS = {"Origin": WEB_ORIGIN}

FAKE_EMAIL = "fake-email-7f3a@example.com"
FAKE_NOT_AN_EMAIL = "fake-not-an-email-5a1b"
FAKE_PASSWORD = "fake-password-9c1e"
FAKE_SHORT_PASSWORD = "fake-pw-3d"
FAKE_SESSION_TOKEN = "fake-session-token-4b2d"
FAKE_CRASH_MESSAGE = "fake-crash-detail-e8d0"
FAKE_SECRETS = (
    FAKE_EMAIL,
    FAKE_NOT_AN_EMAIL,
    FAKE_PASSWORD,
    FAKE_SHORT_PASSWORD,
    FAKE_SESSION_TOKEN,
    FAKE_CRASH_MESSAGE,
)


class StoreUrlsForTests(BaseSettings):
    """The test Postgres and Valkey, from `TEST_DATABASE_URL` and `TEST_VALKEY_URL` (environment or `backend/.env`)."""

    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="TEST_", extra="ignore"
    )

    database_url: SecretStr
    valkey_url: SecretStr


def make_test_settings(web_origin: str = WEB_ORIGIN) -> Settings:
    """Settings for tests: the `TEST_` store URLs, never the dev ones from `backend/.env`."""
    store_urls = StoreUrlsForTests()
    return Settings(
        _env_file=None,
        web_origin=web_origin,
        database_url=store_urls.database_url,
        valkey_url=store_urls.valkey_url,
    )


def assert_error(
    response: httpx2.Response, http_status: int, code: str
) -> dict[str, Any]:
    """Check a response has the standard error shape and IDs matching its headers; return the error object."""
    assert response.status_code == http_status
    error_object = response.json()["error"]
    assert error_object["code"] == code
    assert isinstance(error_object["message"], str)
    assert error_object["request_id"] == response.headers["X-Request-ID"]
    assert error_object["correlation_id"] == response.headers["X-Correlation-ID"]
    return error_object
