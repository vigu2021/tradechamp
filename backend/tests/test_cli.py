"""The `tradechamp` command, run through `main` with its password prompts faked.

These tests are not async: `main` starts its own event loop, like the real command, and an event loop can't
start inside another. The command commits to the test database for real, so its user is deleted after each test.
"""

from collections.abc import Iterator
from typing import Final

import anyio
import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select

from app.cli import EXIT_BAD_INPUT, EXIT_FAILED, EXIT_INTERRUPTED, EXIT_OK, main
from app.core.config import Settings
from app.core.db import create_database_engine
from app.users.models import Role, User
from tests.helpers import FAKE_EMAIL, FAKE_NOT_AN_EMAIL, FAKE_PASSWORD, FAKE_SHORT_PASSWORD, UNREACHABLE_DATABASE_URL, make_test_settings

OTHER_FAKE_PASSWORD: Final = "fake-password-other-71d2"

type PromptAnswer = str | BaseException


@pytest.fixture
def cli_settings(migrated_test_database_url: SecretStr, monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    """Point the command at the test database, and delete the user it created after the test."""
    test_settings = make_test_settings()
    monkeypatch.setattr("app.cli.get_settings", lambda: test_settings)
    yield test_settings
    anyio.run(_delete_user, migrated_test_database_url, FAKE_EMAIL)


def test_create_admin_creates_an_admin(cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD)

    exit_code = main(["create-admin", FAKE_EMAIL])

    output = capsys.readouterr()
    assert exit_code == EXIT_OK
    assert output.out.startswith("Created admin ")
    assert "admin_created" in output.err
    assert FAKE_EMAIL not in output.err
    assert FAKE_PASSWORD not in output.out + output.err
    assert anyio.run(_find_role, cli_settings.database_url, FAKE_EMAIL) is Role.ADMIN


@pytest.mark.usefixtures("cli_settings")
def test_create_admin_refuses_an_email_that_has_an_account(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD, OTHER_FAKE_PASSWORD, OTHER_FAKE_PASSWORD)
    main(["create-admin", FAKE_EMAIL])
    capsys.readouterr()

    exit_code = main(["create-admin", FAKE_EMAIL.upper()])

    assert exit_code == EXIT_FAILED
    assert capsys.readouterr().err.strip() == "An account with this email already exists."


@pytest.mark.parametrize(
    ("password", "password_again"),
    [(FAKE_SHORT_PASSWORD, FAKE_SHORT_PASSWORD), ("x" * 129, "x" * 129), (FAKE_PASSWORD, OTHER_FAKE_PASSWORD)],
    ids=["too-short", "too-long", "mismatched"],
)
def test_create_admin_refuses_a_bad_password(
    cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, password: str, password_again: str
) -> None:
    _answer_prompts(monkeypatch, password, password_again)

    exit_code = main(["create-admin", FAKE_EMAIL])

    assert exit_code == EXIT_BAD_INPUT
    assert anyio.run(_find_role, cli_settings.database_url, FAKE_EMAIL) is None


@pytest.mark.usefixtures("cli_settings")
def test_create_admin_refuses_an_invalid_email_before_asking_for_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer_prompts(monkeypatch)

    with pytest.raises(SystemExit) as exited:
        main(["create-admin", FAKE_NOT_AN_EMAIL])

    assert exited.value.code == EXIT_BAD_INPUT


@pytest.mark.usefixtures("cli_settings")
def test_create_admin_stops_quietly_on_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer_prompts(monkeypatch, KeyboardInterrupt())

    assert main(["create-admin", FAKE_EMAIL]) == EXIT_INTERRUPTED


def test_create_admin_says_when_postgres_is_unreachable(
    cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    unreachable_settings = cli_settings.model_copy(update={"database_url": UNREACHABLE_DATABASE_URL})
    monkeypatch.setattr("app.cli.get_settings", lambda: unreachable_settings)
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD)

    exit_code = main(["create-admin", FAKE_EMAIL])

    assert exit_code == EXIT_FAILED
    assert capsys.readouterr().err.strip().endswith("Can't reach Postgres. Is it running?")


def _answer_prompts(monkeypatch: pytest.MonkeyPatch, *answers: PromptAnswer) -> None:
    """Answer the command's password prompts in order; an exception answer is raised, like Ctrl+C at a prompt."""
    remaining_answers = iter(answers)

    def fake_getpass(_prompt: str) -> str:
        answer = next(remaining_answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr("app.cli.getpass", fake_getpass)


async def _find_role(database_url: SecretStr, email: str) -> Role | None:
    database_engine = create_database_engine(database_url)
    try:
        async with database_engine.connect() as connection:
            return await connection.scalar(select(User.role).where(User.email == email))
    finally:
        await database_engine.dispose()


async def _delete_user(database_url: SecretStr, email: str) -> None:
    database_engine = create_database_engine(database_url)
    try:
        async with database_engine.begin() as connection:
            await connection.execute(delete(User).where(User.email == email))
    finally:
        await database_engine.dispose()
