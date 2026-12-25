import io

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from redis.asyncio import Redis
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models import Base
from tests import helpers
from tests.helpers import alembic_config_for_test_database, make_test_settings, refuse_a_valkey_that_saves_to_disk


@pytest.fixture
def main_folder_stores(monkeypatch: pytest.MonkeyPatch) -> None:
    """Act as the main folder with its own valid stores, so a refusal is only about the setting a test changes."""
    monkeypatch.setattr(helpers, "worktree_slot", lambda _: helpers.MAIN_FOLDER_SLOT)
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp_test")
    monkeypatch.setenv("TEST_VALKEY_URL", "redis://127.0.0.1:6382/0")


def test_migrations_have_a_single_head() -> None:
    script_directory = ScriptDirectory.from_config(alembic_config_for_test_database())

    assert len(script_directory.get_heads()) == 1


def test_migrations_upgrade_downgrade_and_upgrade_again() -> None:
    alembic_config = alembic_config_for_test_database()
    head_revision = ScriptDirectory.from_config(alembic_config).get_current_head()

    command.upgrade(alembic_config, "head")
    assert _applied_revision(alembic_config) == head_revision
    command.downgrade(alembic_config, "base")
    assert _applied_revision(alembic_config) is None
    command.upgrade(alembic_config, "head")
    assert _applied_revision(alembic_config) == head_revision


@pytest.mark.anyio
async def test_models_match_the_migrations(database_engine: AsyncEngine) -> None:
    async with database_engine.connect() as connection:
        differences = await connection.run_sync(_differences_between_models_and_database)

    assert differences == []


@pytest.mark.usefixtures("main_folder_stores")
@pytest.mark.parametrize(
    "test_database_url",
    [
        "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp",
        "postgresql+psycopg://tester:tester@127.0.0.1:5432",
        "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp_test?dbname=tradechamp",
        "postgresql+psycopg://tester:tester@db.example.com:5432/tradechamp_test",
        "postgresql+psycopg://tester:tester@127.0.0.1:5433/tradechamp_test",
    ],
    ids=["dev-database", "no-database", "dbname-override", "remote-host", "other-local-port"],
)
def test_test_settings_refuse_a_database_that_is_not_a_test_one(monkeypatch: pytest.MonkeyPatch, test_database_url: str) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", test_database_url)

    with pytest.raises(ValueError, match="TEST_DATABASE_URL"):
        make_test_settings()


@pytest.mark.usefixtures("main_folder_stores")
def test_test_settings_refuse_an_environment_that_redirects_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PGHOSTADDR", "192.0.2.1")

    with pytest.raises(ValueError, match="PGHOSTADDR"):
        make_test_settings()


@pytest.mark.usefixtures("main_folder_stores")
@pytest.mark.parametrize(
    "test_valkey_url",
    [
        "redis://127.0.0.1:6381/0",
        "redis://cache.example.com:6382/0",
        "unix://localhost:6382/tmp/other-valkey.sock",
        "redis://127.0.0.1:6382/1",
        "redis://127.0.0.1:6382/0?db=1",
    ],
    ids=["dev-valkey", "remote-host", "unix-socket", "end-to-end-database", "db-override"],
)
def test_test_settings_refuse_a_valkey_that_is_not_the_test_one(monkeypatch: pytest.MonkeyPatch, test_valkey_url: str) -> None:
    monkeypatch.setenv("TEST_VALKEY_URL", test_valkey_url)

    with pytest.raises(ValueError, match="TEST_VALKEY_URL"):
        make_test_settings()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "persistence", [{"appendonly": "yes", "save": ""}, {"appendonly": "no", "save": "3600 1"}], ids=["append-only-file", "snapshots"]
)
async def test_a_valkey_that_saves_to_disk_is_refused(
    valkey_client: Redis, monkeypatch: pytest.MonkeyPatch, persistence: dict[str, str]
) -> None:
    async def config_get(*_settings: str) -> dict[str, str]:
        return persistence

    monkeypatch.setattr(valkey_client, "config_get", config_get)

    with pytest.raises(RuntimeError, match="memory-only"):
        await refuse_a_valkey_that_saves_to_disk(valkey_client)


def _differences_between_models_and_database(connection: Connection) -> list[object]:
    """What `alembic revision --autogenerate` would write: empty when every model change has a migration."""
    return compare_metadata(MigrationContext.configure(connection), Base.metadata)


def _applied_revision(alembic_config: Config) -> str | None:
    """The revision recorded in the test database, as `alembic current` prints it."""
    printed_output = io.StringIO()
    alembic_config.stdout = printed_output
    command.current(alembic_config)
    printed_words = printed_output.getvalue().split()
    return printed_words[0] if printed_words else None
