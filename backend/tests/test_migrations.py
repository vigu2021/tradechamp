from pathlib import Path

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

    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")


def _alembic_config_for_test_database() -> Config:
    """Alembic's settings from `pyproject.toml`, pointed at the test database (see `migrations/env.py`)."""
    return Config(toml_file=PYPROJECT_FILE, attributes={"database_url": make_test_settings().database_url})
