"""`tradechamp create-admin`, run through `main` with its password prompts faked.

These tests are not async: `main` starts its own event loop, like the real command, and an event loop can't
start inside another. Tests that reach the database commit for real, so their user is deleted before and after.
Tests of the input checks replace the database step with one that fails, proving bad input never reaches it.
"""

import json
import warnings
from collections.abc import Iterator
from getpass import GetPassWarning
from typing import Final

import anyio
import pytest
import sqlalchemy.exc
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.schemas import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.cli.command import EXIT_BAD_INPUT, EXIT_FAILED, EXIT_INTERRUPTED, EXIT_OK
from app.cli.main import main
from app.core.config import LogFormat, Settings
from app.core.db import create_database_engine
from app.users.models import Role, User
from tests.support.helpers import (
    FAKE_CRASH_MESSAGE,
    FAKE_EMAIL,
    FAKE_NOT_AN_EMAIL,
    FAKE_PASSWORD,
    FAKE_SHORT_PASSWORD,
    UNREACHABLE_DATABASE_URL,
    make_test_settings,
)

OTHER_FAKE_PASSWORD: Final = "fake-password-other-71d2"
MIXED_CASE_FAKE_EMAIL: Final = FAKE_EMAIL.capitalize()
QUERY_ERROR_WITH_ROW_VALUES: Final = sqlalchemy.exc.ProgrammingError("INSERT INTO users", None, Exception(FAKE_CRASH_MESSAGE))

type PromptAnswer = str | BaseException


class DatabaseReachedError(Exception):
    """Raised by the faked database step: the command got past its input checks."""


@pytest.fixture
def cli_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Point the command at the test settings, with JSON logs so tests can read the log lines."""
    test_settings = make_test_settings().model_copy(update={"log_format": LogFormat.JSON})
    monkeypatch.setattr("app.cli.create_admin.get_settings", lambda: test_settings)
    return test_settings


@pytest.fixture
def no_fake_user(migrated_test_database_url: SecretStr) -> Iterator[None]:
    """Delete the user the command creates, before the test (in case a killed run left one) and after."""
    anyio.run(_delete_user, migrated_test_database_url, FAKE_EMAIL)
    yield
    anyio.run(_delete_user, migrated_test_database_url, FAKE_EMAIL)


@pytest.fixture
def database_step_reached(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the database step with one that raises `DatabaseReachedError`."""

    async def reach_database(*_step_arguments: object) -> User:
        raise DatabaseReachedError

    monkeypatch.setattr("app.cli.create_admin._create_admin_in_database", reach_database)


@pytest.mark.usefixtures("no_fake_user")
def test_create_admin_creates_an_admin(cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD)

    exit_code = main(["create-admin", MIXED_CASE_FAKE_EMAIL])

    output = capsys.readouterr()
    created_user = anyio.run(_find_user, cli_settings.database_url, FAKE_EMAIL)
    assert exit_code == EXIT_OK
    assert created_user is not None
    assert created_user.role is Role.ADMIN
    assert output.out == f"Created admin {created_user.id} ({FAKE_EMAIL}).\n"
    log_lines = [json.loads(log_line) for log_line in output.err.splitlines()]
    assert {"event": "admin_created", "user_id": created_user.id}.items() <= log_lines[-1].items()
    assert FAKE_EMAIL not in output.err
    assert FAKE_PASSWORD not in output.out + output.err


@pytest.mark.usefixtures("cli_settings", "no_fake_user")
def test_create_admin_refuses_an_email_that_has_an_account(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD, OTHER_FAKE_PASSWORD, OTHER_FAKE_PASSWORD)
    assert main(["create-admin", FAKE_EMAIL]) == EXIT_OK
    capsys.readouterr()

    exit_code = main(["create-admin", FAKE_EMAIL.upper()])

    assert exit_code == EXIT_FAILED
    assert capsys.readouterr().err.strip() == "An account with this email already exists."


@pytest.mark.usefixtures("cli_settings", "database_step_reached")
@pytest.mark.parametrize("password_length", [MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH])
def test_create_admin_accepts_a_password_at_either_length_limit(monkeypatch: pytest.MonkeyPatch, password_length: int) -> None:
    password = "x" * password_length
    _answer_prompts(monkeypatch, password, password)

    with pytest.raises(DatabaseReachedError):
        main(["create-admin", FAKE_EMAIL])


@pytest.mark.usefixtures("cli_settings", "database_step_reached")
@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ((FAKE_SHORT_PASSWORD, FAKE_SHORT_PASSWORD), "The password must be 12 to 128 characters."),
        (("x" * (MAX_PASSWORD_LENGTH + 1),) * 2, "The password must be 12 to 128 characters."),
        ((FAKE_PASSWORD, OTHER_FAKE_PASSWORD), "The passwords don't match."),
        ((EOFError(),), "No password given."),
        ((FAKE_PASSWORD, EOFError()), "No password given."),
    ],
    ids=["too-short", "too-long", "mismatched", "ctrl-d-at-first-prompt", "ctrl-d-at-second-prompt"],
)
def test_create_admin_refuses_a_bad_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answers: tuple[PromptAnswer, ...], message: str
) -> None:
    _answer_prompts(monkeypatch, *answers)

    exit_code = main(["create-admin", FAKE_EMAIL])

    assert exit_code == EXIT_BAD_INPUT
    assert capsys.readouterr().err.strip() == message


@pytest.mark.usefixtures("cli_settings", "database_step_reached")
def test_create_admin_refuses_to_read_the_password_without_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no terminal, `getpass` warns and then reads stdin in plain sight; the command must stop at the warning."""

    def getpass_without_terminal(_prompt: str) -> str:
        warnings.warn("Can not control echo on the terminal.", GetPassWarning, stacklevel=2)
        return FAKE_PASSWORD

    monkeypatch.setattr("app.cli.create_admin.getpass", getpass_without_terminal)

    exit_code = main(["create-admin", FAKE_EMAIL])

    assert exit_code == EXIT_BAD_INPUT
    assert "needs a terminal" in capsys.readouterr().err


@pytest.mark.usefixtures("cli_settings", "database_step_reached")
def test_create_admin_refuses_an_invalid_email_before_asking_for_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer_prompts(monkeypatch)

    with pytest.raises(SystemExit) as exited:
        main(["create-admin", FAKE_NOT_AN_EMAIL])

    assert exited.value.code == EXIT_BAD_INPUT


@pytest.mark.usefixtures("cli_settings", "database_step_reached")
def test_create_admin_stops_quietly_on_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer_prompts(monkeypatch, KeyboardInterrupt())

    assert main(["create-admin", FAKE_EMAIL]) == EXIT_INTERRUPTED


def test_create_admin_says_when_postgres_is_unreachable(
    cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    unreachable_settings = cli_settings.model_copy(update={"database_url": UNREACHABLE_DATABASE_URL})
    monkeypatch.setattr("app.cli.create_admin.get_settings", lambda: unreachable_settings)
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD)

    exit_code = main(["create-admin", FAKE_EMAIL])

    assert exit_code == EXIT_FAILED
    assert capsys.readouterr().err.startswith("Couldn't reach Postgres")


@pytest.mark.usefixtures("cli_settings")
def test_create_admin_never_shows_a_database_error_message(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Postgres error messages can hold row values; only the error's type is logged."""

    async def failing_create_admin(*_arguments: object, **_keyword_arguments: object) -> User:
        raise QUERY_ERROR_WITH_ROW_VALUES

    monkeypatch.setattr("app.cli.create_admin.create_admin", failing_create_admin)
    _answer_prompts(monkeypatch, FAKE_PASSWORD, FAKE_PASSWORD)

    exit_code = main(["create-admin", FAKE_EMAIL])

    output = capsys.readouterr()
    assert exit_code == EXIT_FAILED
    assert "admin_creation_failed" in output.err
    assert output.err.rstrip().endswith("Couldn't create the admin because of a database error (logged above).")
    assert FAKE_CRASH_MESSAGE not in output.out + output.err


def _answer_prompts(monkeypatch: pytest.MonkeyPatch, *answers: PromptAnswer) -> None:
    """Answer the command's password prompts in order; an exception answer is raised, like Ctrl+C at a prompt."""
    remaining_answers = iter(answers)

    def fake_getpass(_prompt: str) -> str:
        answer = next(remaining_answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr("app.cli.create_admin.getpass", fake_getpass)


async def _find_user(database_url: SecretStr, email: str) -> User | None:
    database_engine = create_database_engine(database_url)
    try:
        async with AsyncSession(database_engine) as database_session:
            return await database_session.scalar(select(User).where(User.email == email))
    finally:
        await database_engine.dispose()


async def _delete_user(database_url: SecretStr, email: str) -> None:
    database_engine = create_database_engine(database_url)
    try:
        async with database_engine.begin() as connection:
            await connection.execute(delete(User).where(User.email == email))
    finally:
        await database_engine.dispose()
