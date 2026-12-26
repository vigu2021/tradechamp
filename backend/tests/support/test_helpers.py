from pathlib import Path
from typing import Final

import pytest
from redis.asyncio import Redis

from tests.support import helpers
from tests.support.helpers import MAIN_FOLDER_SLOT, make_test_settings, refuse_a_valkey_that_saves_to_disk, worktree_slot

DATABASE_SERVER: Final = "postgresql+psycopg://tester:tester@127.0.0.1:5432"
VALKEY_SERVER: Final = "redis://127.0.0.1:6382"


@pytest.fixture
def main_folder_stores(monkeypatch: pytest.MonkeyPatch) -> None:
    """Act as the main folder with its own valid stores, so a refusal is only about the setting a test changes."""
    monkeypatch.setattr(helpers, "worktree_slot", lambda _: helpers.MAIN_FOLDER_SLOT)
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp_test")
    monkeypatch.setenv("TEST_VALKEY_URL", "redis://127.0.0.1:6382/0")


def test_the_main_folder_has_slot_0_whatever_its_name(tmp_path: Path) -> None:
    main_folder = tmp_path / "w2"
    (main_folder / ".git").mkdir(parents=True)

    assert worktree_slot(main_folder) == MAIN_FOLDER_SLOT


@pytest.mark.parametrize(("folder_name", "slot"), [("w2", 2), ("w3", 3), ("w4", 4)])
def test_a_builders_worktree_has_its_folders_slot(tmp_path: Path, folder_name: str, slot: int) -> None:
    assert worktree_slot(_make_worktree(tmp_path, folder_name)) == slot


@pytest.mark.parametrize("folder_name", ["w0", "w1", "w5", "page-designs"])
def test_any_other_worktree_is_refused(tmp_path: Path, folder_name: str) -> None:
    with pytest.raises(ValueError, match=r"scripts/worktree\.sh"):
        worktree_slot(_make_worktree(tmp_path, folder_name))


def test_a_folder_without_git_is_refused_even_with_a_slots_name(tmp_path: Path) -> None:
    half_deleted_worktree = tmp_path / "w2"
    half_deleted_worktree.mkdir()

    with pytest.raises(ValueError, match=r"scripts/worktree\.sh"):
        worktree_slot(half_deleted_worktree)


@pytest.mark.parametrize(
    ("slot", "database_name", "valkey_database"),
    [(0, "tradechamp_test", 0), (2, "tradechamp_w2_test", 2), (3, "tradechamp_w3_test", 3), (4, "tradechamp_w4_test", 4)],
)
def test_each_folder_gets_its_own_stores(monkeypatch: pytest.MonkeyPatch, slot: int, database_name: str, valkey_database: int) -> None:
    _act_as_slot(monkeypatch, slot)
    _set_store_urls(monkeypatch, database_name, valkey_database)

    test_settings = make_test_settings()

    assert test_settings.database_url.get_secret_value().endswith(f"/{database_name}")
    assert test_settings.valkey_url.get_secret_value().endswith(f"/{valkey_database}")


@pytest.mark.parametrize(
    ("slot", "database_name", "valkey_database", "refused_setting"),
    [
        (0, "tradechamp_w2_test", 0, "TEST_DATABASE_URL"),
        (0, "tradechamp_test", 2, "TEST_VALKEY_URL"),
        (2, "tradechamp_test", 2, "TEST_DATABASE_URL"),
        (2, "tradechamp_w2_test", 0, "TEST_VALKEY_URL"),
        (2, "tradechamp_w2", 2, "TEST_DATABASE_URL"),
        (2, "tradechamp_w3_test", 3, "TEST_DATABASE_URL"),
        (2, "tradechamp_w2_test", 3, "TEST_VALKEY_URL"),
    ],
    ids=[
        "main-with-worktree-database",
        "main-with-worktree-valkey",
        "worktree-with-main-database",
        "worktree-with-main-valkey",
        "worktree-with-its-dev-database",
        "worktree-with-another-ones-pair",
        "worktree-with-another-ones-valkey",
    ],
)
def test_another_folders_stores_are_refused(
    monkeypatch: pytest.MonkeyPatch, slot: int, database_name: str, valkey_database: int, refused_setting: str
) -> None:
    _act_as_slot(monkeypatch, slot)
    _set_store_urls(monkeypatch, database_name, valkey_database)

    with pytest.raises(ValueError, match=rf"^{refused_setting}"):
        make_test_settings()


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


def _make_worktree(parent_folder: Path, folder_name: str) -> Path:
    worktree_folder = parent_folder / folder_name
    worktree_folder.mkdir()
    (worktree_folder / ".git").write_text("gitdir: /somewhere/.git/worktrees/example\n")
    return worktree_folder


def _act_as_slot(monkeypatch: pytest.MonkeyPatch, slot: int) -> None:
    monkeypatch.setattr(helpers, "worktree_slot", lambda _: slot)


def _set_store_urls(monkeypatch: pytest.MonkeyPatch, database_name: str, valkey_database: int) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", f"{DATABASE_SERVER}/{database_name}")
    monkeypatch.setenv("TEST_VALKEY_URL", f"{VALKEY_SERVER}/{valkey_database}")
