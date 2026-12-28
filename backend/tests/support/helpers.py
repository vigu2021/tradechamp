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

PYPROJECT_FILE: Final = Path(__file__).parents[2] / "pyproject.toml"
REPO_FOLDER: Final = Path(__file__).parents[3]

# A builder's worktree is a numbered slot, and its number picks its stores and ports (see `scripts/worktree.sh`).
# There is no slot 1: that Valkey database belongs to the end-to-end tests.
MAIN_FOLDER_SLOT: Final = 0
WORKTREE_SLOTS: Final[dict[str, int]] = {"w2": 2, "w3": 3, "w4": 4}

FAKE_SECRETS: Final = (FAKE_EMAIL, FAKE_NOT_AN_EMAIL, FAKE_PASSWORD, FAKE_SHORT_PASSWORD, FAKE_SESSION_TOKEN, FAKE_CRASH_MESSAGE)


class OpenClient(Protocol):
    """The `open_client_with` fixture: a client for an app with some settings replaced."""

    async def __call__(self, **setting_overrides: object) -> httpx2.AsyncClient: ...


def make_test_settings() -> Settings:
    """Settings for tests: every setting is read with a `TEST_` prefix (`TEST_DATABASE_URL`, `TEST_VALKEY_URL`),
    so the dev values in `backend/.env` are never used.

    Raises `ValueError` unless both stores are the ones of the folder the tests run in, and pass
    `refuse_unsafe_stores`: tests drop the tables and empty the Valkey database, so two folders must never share them.
    """
    slot = worktree_slot(REPO_FOLDER)
    database_name = "tradechamp_test" if slot == MAIN_FOLDER_SLOT else f"tradechamp_w{slot}_test"
    test_settings = Settings(_env_prefix="TEST_", web_origin=WEB_ORIGIN, session_cookie_secure=False)
    refuse_unsafe_stores(test_settings, env_prefix="TEST_", database_name=database_name, valkey_database=slot)
    return test_settings


def worktree_slot(repo_folder: Path) -> int:
    """Raises `ValueError` for a folder with no stores of its own, such as a worktree made by hand or half deleted."""
    # Git gives the main folder a `.git` directory, and each worktree a `.git` file.
    git_path = repo_folder / ".git"
    if git_path.is_dir():
        return MAIN_FOLDER_SLOT

    slot = WORKTREE_SLOTS.get(repo_folder.name) if git_path.is_file() else None
    if slot is None:
        message = f"The folder {repo_folder.name!r} has no test stores of its own: make one with scripts/worktree.sh"
        raise ValueError(message)
    return slot


def refuse_unsafe_stores(settings: Settings, *, env_prefix: str, database_name: str, valkey_database: int) -> None:
    """Check the settings name stores that may be wiped. `env_prefix` only names the settings in the errors.

    Raises `ValueError` unless the database is on the compose Postgres (`127.0.0.1:5432`) with that name,
    `PGHOSTADDR` is unset (it would override the host), and Valkey is the compose valkey-test
    (`127.0.0.1:6382`) with that database number. Neither URL may have query options: `?dbname=` and `?db=` would
    override what was checked.
    """
    database_url = make_url(settings.database_url.get_secret_value())
    if database_url.database != database_name or database_url.query:
        message = f"{env_prefix}DATABASE_URL must name the database {database_name}, with no query options; got {database_url.database!r}"
        raise ValueError(message)
    database_address = (database_url.host, database_url.port)
    if database_address not in TEST_DATABASE_ADDRESSES:
        message = f"{env_prefix}DATABASE_URL must be on the compose Postgres (127.0.0.1:5432); got {database_address}"
        raise ValueError(message)
    if "PGHOSTADDR" in os.environ:
        message = f"Unset PGHOSTADDR: Postgres's client library connects there instead of to {env_prefix}DATABASE_URL's host"
        raise ValueError(message)

    valkey_url = urlsplit(settings.valkey_url.get_secret_value())
    valkey_address = (valkey_url.scheme, valkey_url.hostname, valkey_url.port)
    if valkey_address not in TEST_VALKEY_ADDRESSES:
        message = f"{env_prefix}VALKEY_URL must be the compose valkey-test (redis://127.0.0.1:6382); got {valkey_address}"
        raise ValueError(message)
    if valkey_url.path != f"/{valkey_database}" or valkey_url.query:
        message = f"{env_prefix}VALKEY_URL must end in /{valkey_database}, with no query options; got {valkey_url.path!r}"
        raise ValueError(message)


async def refuse_a_valkey_that_saves_to_disk(valkey_client: Redis) -> None:
    """Raises `RuntimeError` unless both ways of saving to disk are off, as in valkey-test: tests empty it."""
    persistence = await valkey_client.config_get("appendonly", "save")
    if persistence != {"appendonly": "no", "save": ""}:
        message = "Tests empty their Valkey, so it must be the memory-only valkey-test; this one saves to disk"
        raise RuntimeError(message)


def alembic_config_for_test_database() -> Config:
    """Alembic's settings from `pyproject.toml`, pointed at the test database (see `migrations/env.py`)."""
    return alembic_config_for(make_test_settings().database_url)


def alembic_config_for(database_url: SecretStr) -> Config:
    return Config(toml_file=PYPROJECT_FILE, attributes={"database_url": database_url})


def assert_error(response: httpx2.Response, http_status: int, code: str) -> dict[str, Any]:
    """Check a response has the standard error shape and IDs matching its headers; return the error object."""
    assert response.status_code == http_status
    error_object = response.json()["error"]
    assert error_object["code"] == code
    assert isinstance(error_object["message"], str)
    assert error_object["request_id"] == response.headers["X-Request-ID"]
    assert error_object["correlation_id"] == response.headers["X-Correlation-ID"]
    return error_object


async def sign_up(client: httpx2.AsyncClient, email: str, password: str) -> httpx2.Response:
    """The client keeps the session cookie, so it is logged in afterwards."""
    return await client.post("/auth/signup", json={"email": email, "password": password}, headers=ORIGIN_HEADERS)
