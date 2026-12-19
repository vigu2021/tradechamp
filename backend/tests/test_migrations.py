import io
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from tests.helpers import make_test_settings

PYPROJECT_FILE = Path(__file__).parents[1] / "pyproject.toml"


def test_migrations_have_a_single_head() -> None:
    script_directory = ScriptDirectory.from_config(_alembic_config_for_test_database())

    assert len(script_directory.get_heads()) == 1


def test_migrations_upgrade_downgrade_and_upgrade_again() -> None:
    alembic_config = _alembic_config_for_test_database()
    head_revision = ScriptDirectory.from_config(alembic_config).get_current_head()

    command.upgrade(alembic_config, "head")
    assert _applied_revision(alembic_config) == head_revision
    command.downgrade(alembic_config, "base")
    assert _applied_revision(alembic_config) is None
    command.upgrade(alembic_config, "head")
    assert _applied_revision(alembic_config) == head_revision


@pytest.mark.parametrize(
    "test_database_url",
    [
        "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp",
        "postgresql+psycopg://tester:tester@127.0.0.1:5432",
        "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp_test?dbname=tradechamp",
    ],
    ids=["dev-database", "no-database", "dbname-override"],
)
def test_test_settings_refuse_a_database_that_is_not_a_test_one(monkeypatch: pytest.MonkeyPatch, test_database_url: str) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", test_database_url)

    with pytest.raises(ValueError, match="TEST_DATABASE_URL"):
        make_test_settings()


def _alembic_config_for_test_database() -> Config:
    """Alembic's settings from `pyproject.toml`, pointed at the test database (see `migrations/env.py`)."""
    return Config(toml_file=PYPROJECT_FILE, attributes={"database_url": make_test_settings().database_url})


def _applied_revision(alembic_config: Config) -> str | None:
    """The revision recorded in the test database, as `alembic current` prints it."""
    printed_output = io.StringIO()
    alembic_config.stdout = printed_output
    command.current(alembic_config)
    printed_words = printed_output.getvalue().split()
    return printed_words[0] if printed_words else None
