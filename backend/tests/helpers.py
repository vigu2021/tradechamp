"""Shared test values and assertions."""

import os
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

import httpx2
from alembic.config import Config
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy import make_url

from app.core.config import Settings

WEB_ORIGIN: Final = "http://localhost:3000"
ORIGIN_HEADERS: Final = {"Origin": WEB_ORIGIN}

FAKE_EMAIL: Final = "fake-email-7f3a@example.com"
FAKE_NOT_AN_EMAIL: Final = "fake-not-an-email-5a1b"
FAKE_PASSWORD: Final = "fake-password-9c1e"
FAKE_SHORT_PASSWORD: Final = "fake-pw-3d"
FAKE_SESSION_TOKEN: Final = "fake-session-token-4b2d"
FAKE_CRASH_MESSAGE: Final = "fake-crash-detail-e8d0"
UNREACHABLE_STORE_CREDENTIALS: Final = "nobody:nothing"
UNREACHABLE_DATABASE_URL: Final = SecretStr(f"postgresql+psycopg://{UNREACHABLE_STORE_CREDENTIALS}@127.0.0.1:1/nothing")
UNREACHABLE_VALKEY_URL: Final = SecretStr(f"redis://{UNREACHABLE_STORE_CREDENTIALS}@127.0.0.1:1/0")

TEST_DATABASE_ADDRESSES: Final = frozenset({("127.0.0.1", 5432), ("localhost", 5432)})
TEST_VALKEY_ADDRESSES: Final = frozenset({("redis", "127.0.0.1", 6382), ("redis", "localhost", 6382)})

PYPROJECT_FILE: Final = Path(__file__).parents[1] / "pyproject.toml"

FAKE_SECRETS: Final = (FAKE_EMAIL, FAKE_NOT_AN_EMAIL, FAKE_PASSWORD, FAKE_SHORT_PASSWORD, FAKE_SESSION_TOKEN, FAKE_CRASH_MESSAGE)


class OpenClient(Protocol):
    """The `open_client_with` fixture: a client for an app with some settings replaced."""

    async def __call__(self, **setting_overrides: object) -> httpx2.AsyncClient: ...


def make_test_settings() -> Settings:
    """Settings for tests: every setting is read with a `TEST_` prefix (`TEST_DATABASE_URL`, `TEST_VALKEY_URL`),
    so the dev values in `backend/.env` are never used.

    Raises `ValueError` unless `TEST_DATABASE_URL` is on the compose Postgres (`127.0.0.1:5432`), names a database
    ending in `_test` and has no query options (`?dbname=` would override the name), and `PGHOSTADDR` is unset (it
    would override the host), since tests drop its tables; and unless `TEST_VALKEY_URL` is the compose valkey-test
    (`127.0.0.1:6382`), since tests empty it.
    """
    test_settings = Settings(_env_prefix="TEST_", web_origin=WEB_ORIGIN, session_cookie_secure=False)
    test_database_url = make_url(test_settings.database_url.get_secret_value())
    database_name = test_database_url.database or ""
    if not database_name.endswith("_test") or test_database_url.query:
        message = f"TEST_DATABASE_URL must name a database ending in _test, with no query options; got {database_name!r}"
        raise ValueError(message)
    test_database_address = (test_database_url.host, test_database_url.port)
    if test_database_address not in TEST_DATABASE_ADDRESSES:
        message = f"TEST_DATABASE_URL must be on the compose Postgres (127.0.0.1:5432); got {test_database_address}"
        raise ValueError(message)
    if "PGHOSTADDR" in os.environ:
        message = "Unset PGHOSTADDR: Postgres's client library connects there instead of to TEST_DATABASE_URL's host"
        raise ValueError(message)
    test_valkey_url = urlsplit(test_settings.valkey_url.get_secret_value())
    test_valkey_address = (test_valkey_url.scheme, test_valkey_url.hostname, test_valkey_url.port)
    if test_valkey_address not in TEST_VALKEY_ADDRESSES:
        message = f"TEST_VALKEY_URL must be the compose valkey-test (redis://127.0.0.1:6382); got {test_valkey_address}"
        raise ValueError(message)
    return test_settings


async def refuse_a_valkey_that_saves_to_disk(valkey_client: Redis) -> None:
    """Raises `RuntimeError` unless both ways of saving to disk are off, as in valkey-test: tests empty it."""
    persistence = await valkey_client.config_get("appendonly", "save")
    if persistence != {"appendonly": "no", "save": ""}:
        message = "TEST_VALKEY_URL must point at the memory-only valkey-test, which tests empty"
        raise RuntimeError(message)


def alembic_config_for_test_database() -> Config:
    """Alembic's settings from `pyproject.toml`, pointed at the test database (see `migrations/env.py`)."""
    return Config(toml_file=PYPROJECT_FILE, attributes={"database_url": make_test_settings().database_url})


def assert_error(response: httpx2.Response, http_status: int, code: str) -> dict[str, Any]:
    """Check a response has the standard error shape and IDs matching its headers; return the error object."""
    assert response.status_code == http_status
    error_object = response.json()["error"]
    assert error_object["code"] == code
    assert isinstance(error_object["message"], str)
    assert error_object["request_id"] == response.headers["X-Request-ID"]
    assert error_object["correlation_id"] == response.headers["X-Correlation-ID"]
    return error_object
