import io
from collections.abc import Iterator
from typing import Final

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models import Base
from tests.support.helpers import alembic_config_for_test_database, make_test_settings

REVISION_BEFORE_PAIRS: Final = "849adbd915ec"
PAIRS_REVISION: Final = "a4b0fd9b3245"


@pytest.fixture
def database_before_pairs() -> Iterator[Engine]:
    """The test database from before `instruments` had `base_asset` and `quote_asset`. Brought back to the latest afterwards."""
    alembic_config = alembic_config_for_test_database()
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, REVISION_BEFORE_PAIRS)
    database_engine = create_engine(make_test_settings().database_url.get_secret_value())
    yield database_engine
    with database_engine.begin() as connection:
        connection.execute(text("DELETE FROM instruments"))
    database_engine.dispose()
    command.upgrade(alembic_config, "head")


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


def test_existing_coins_get_both_halves_of_their_pair(database_before_pairs: Engine) -> None:
    _add_coins(database_before_pairs, [("BTCUSDT", "spot", True), ("BTCUSDT", "perp", True), ("1000PEPEUSDT", "perp", False)])

    command.upgrade(alembic_config_for_test_database(), PAIRS_REVISION)

    with database_before_pairs.connect() as connection:
        coins = connection.execute(text("SELECT symbol, market, is_active, base_asset, quote_asset FROM instruments ORDER BY id")).all()
    assert [tuple(coin) for coin in coins] == [
        ("BTCUSDT", "spot", True, "BTC", "USDT"),
        ("BTCUSDT", "perp", True, "BTC", "USDT"),
        ("1000PEPEUSDT", "perp", False, "1000PEPE", "USDT"),
    ]


@pytest.mark.parametrize("symbol", ["ETHBTC", "USDT"])
def test_a_coin_without_a_clear_pair_stops_the_migration(database_before_pairs: Engine, symbol: str) -> None:
    _add_coins(database_before_pairs, [("BTCUSDT", "spot", True), (symbol, "spot", True)])

    with pytest.raises(IntegrityError):
        command.upgrade(alembic_config_for_test_database(), PAIRS_REVISION)

    assert _applied_revision(alembic_config_for_test_database()) == REVISION_BEFORE_PAIRS


@pytest.mark.anyio
async def test_models_match_the_migrations(database_engine: AsyncEngine) -> None:
    async with database_engine.connect() as connection:
        differences = await connection.run_sync(_differences_between_models_and_database)

    assert differences == []


def _add_coins(database_engine: Engine, coins: list[tuple[str, str, bool]]) -> None:
    statement = text("INSERT INTO instruments (symbol, market, is_active) VALUES (:symbol, :market, :is_active)")
    with database_engine.begin() as connection:
        for symbol, market, is_active in coins:
            connection.execute(statement, {"symbol": symbol, "market": market, "is_active": is_active})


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
