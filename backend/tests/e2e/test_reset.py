from typing import Final

import pytest
from redis.asyncio import Redis

from tests.e2e import reset
from tests.support.helpers import MAIN_FOLDER_SLOT

E2E_DATABASE_URL: Final = "postgresql+psycopg://tester:tester@127.0.0.1:5432/tradechamp_e2e"
E2E_VALKEY_URL: Final = "redis://127.0.0.1:6382/1"


@pytest.fixture(autouse=True)
def main_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    """Act as the main folder, so these tests also pass in a worktree, where the reset refuses to run."""
    monkeypatch.setattr(reset, "worktree_slot", lambda _: MAIN_FOLDER_SLOT)


@pytest.fixture
def steps_run(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the steps that touch a store, in the order they ran. None of them really runs."""
    step_names: list[str] = []

    def record_migration(*_: object) -> None:
        step_names.append("migrate")

    def record_async_step(step: object, *_: object) -> None:
        step_names.append(getattr(step, "__name__", ""))

    monkeypatch.setattr(reset.command, "upgrade", record_migration)
    monkeypatch.setattr(reset.anyio, "run", record_async_step)
    return step_names


@pytest.mark.parametrize(
    ("database_url", "valkey_url", "refused_setting"),
    [
        (E2E_DATABASE_URL.replace("tradechamp_e2e", "tradechamp"), E2E_VALKEY_URL, "DATABASE_URL"),
        (E2E_DATABASE_URL.replace("tradechamp_e2e", "tradechamp_test"), E2E_VALKEY_URL, "DATABASE_URL"),
        (f"{E2E_DATABASE_URL}?dbname=tradechamp", E2E_VALKEY_URL, "DATABASE_URL"),
        (E2E_DATABASE_URL.replace("127.0.0.1", "db.example.com"), E2E_VALKEY_URL, "DATABASE_URL"),
        (E2E_DATABASE_URL, "redis://127.0.0.1:6381/1", "VALKEY_URL"),
        (E2E_DATABASE_URL, "redis://127.0.0.1:6382/0", "VALKEY_URL"),
        (E2E_DATABASE_URL, f"{E2E_VALKEY_URL}?db=0", "VALKEY_URL"),
    ],
    ids=["dev-database", "pytest-database", "dbname-override", "remote-host", "dev-valkey", "pytest-valkey", "db-override"],
)
def test_the_reset_touches_nothing_when_a_store_is_not_its_own(
    monkeypatch: pytest.MonkeyPatch, steps_run: list[str], database_url: str, valkey_url: str, refused_setting: str
) -> None:
    _set_store_urls(monkeypatch, database_url, valkey_url)

    with pytest.raises(ValueError, match=rf"^{refused_setting}"):
        reset.main()

    assert steps_run == []


def test_the_reset_refuses_to_run_in_a_worktree(monkeypatch: pytest.MonkeyPatch, steps_run: list[str]) -> None:
    _set_store_urls(monkeypatch, E2E_DATABASE_URL, E2E_VALKEY_URL)
    monkeypatch.setattr(reset, "worktree_slot", lambda _: 2)

    with pytest.raises(ValueError, match="worktree"):
        reset.main()

    assert steps_run == []


def test_the_reset_checks_valkey_before_changing_anything(monkeypatch: pytest.MonkeyPatch, steps_run: list[str]) -> None:
    _set_store_urls(monkeypatch, E2E_DATABASE_URL, E2E_VALKEY_URL)

    reset.main()

    assert steps_run == ["_check_valkey", "migrate", "_empty_valkey", "_leave_one_account"]


def test_the_reset_changes_nothing_when_valkey_saves_to_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    changes_made: list[str] = []

    async def config_get(*_: object) -> dict[str, str]:
        return {"appendonly": "yes", "save": ""}

    async def record_change(*_: object) -> None:
        changes_made.append("store changed")

    _set_store_urls(monkeypatch, E2E_DATABASE_URL, E2E_VALKEY_URL)
    monkeypatch.setattr(Redis, "config_get", config_get)
    monkeypatch.setattr(reset.command, "upgrade", lambda *_: changes_made.append("migrated"))
    monkeypatch.setattr(reset, "_empty_valkey", record_change)
    monkeypatch.setattr(reset, "_leave_one_account", record_change)

    with pytest.raises(RuntimeError, match="saves to disk"):
        reset.main()

    assert changes_made == []


def _set_store_urls(monkeypatch: pytest.MonkeyPatch, database_url: str, valkey_url: str) -> None:
    monkeypatch.setenv("WEB_ORIGIN", "http://localhost:3100")
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("VALKEY_URL", valkey_url)
