"""The `tradechamp` command, for jobs run by hand on the server: `uv run tradechamp create-admin <email>`."""

import argparse
import sys
import warnings
from collections.abc import Sequence
from enum import StrEnum
from getpass import GetPassWarning, getpass
from typing import Final

import anyio
import sqlalchemy.exc
import structlog
from pydantic import validate_email

from app.auth.schemas import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.auth.service import create_admin
from app.core.config import Settings, get_settings
from app.core.db import create_database_engine, create_database_session_factory, is_postgres_query_error
from app.core.errors.codes import AppError
from app.core.logging import configure_logging
from app.users.models import User

log = structlog.get_logger()

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_BAD_INPUT: Final = 2
EXIT_INTERRUPTED: Final = 130

POSTGRES_CONNECTION_ERRORS: Final = (sqlalchemy.exc.OperationalError, sqlalchemy.exc.TimeoutError)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code, which the `tradechamp` script exits with.

    Bad arguments make argparse print the usage and exit with code 2 (`SystemExit`).
    """
    command_arguments = _build_parser().parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_format, settings.log_level)

    try:
        return command_arguments.run(command_arguments, settings)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return EXIT_INTERRUPTED


def _build_parser() -> argparse.ArgumentParser:
    """Each command is a subparser whose `run` default is the function that carries it out."""
    parser = argparse.ArgumentParser(prog="tradechamp", description="Tradechamp jobs run by hand on the server.")
    commands = parser.add_subparsers(required=True, metavar="command")

    create_admin_parser = commands.add_parser("create-admin", help="create an admin account (asks for the password)")
    create_admin_parser.add_argument("email", type=_email_argument, help="the new admin's email; it must not have an account yet")
    create_admin_parser.set_defaults(run=_run_create_admin)

    return parser


def _email_argument(value: str) -> str:
    """Check an email with the same validator as signup's `EmailStr`, so the command can't create an account signup would refuse."""
    try:
        _display_name, email = validate_email(value)
    except ValueError:
        message = "not a valid email address"
        raise argparse.ArgumentTypeError(message) from None
    return email


def _run_create_admin(command_arguments: argparse.Namespace, settings: Settings) -> int:
    """Ask for the password twice, then create the admin. Raises `KeyboardInterrupt` on Ctrl+C."""
    try:
        password = _read_new_password()
    except _PasswordRefusedError as refused:
        return _fail(refused.problem, EXIT_BAD_INPUT)

    try:
        admin = anyio.run(_create_admin_in_database, settings, command_arguments.email, password)
    except AppError as app_error:
        return _fail(app_error.error_code.default_message, EXIT_FAILED)
    except sqlalchemy.exc.SQLAlchemyError as database_error:
        return _report_database_error(database_error)

    print(f"Created admin {admin.id} ({admin.email}).")
    return EXIT_OK


def _read_new_password() -> str:
    """Ask for the password twice, hidden, and check it with signup's rules. Raises `_PasswordRefusedError`."""
    try:
        password = _ask_hidden("Password: ")
        password_again = _ask_hidden("Password (again): ")
    except EOFError:
        raise _PasswordRefusedError(_PasswordProblem.NOT_GIVEN) from None
    except GetPassWarning:
        raise _PasswordRefusedError(_PasswordProblem.NO_TERMINAL) from None

    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise _PasswordRefusedError(_PasswordProblem.WRONG_LENGTH)
    if password_again != password:
        raise _PasswordRefusedError(_PasswordProblem.MISMATCH)
    return password


def _ask_hidden(prompt: str) -> str:
    """Prompt without echoing. With no terminal, `getpass` would warn and read stdin in plain sight: that warning is
    raised as `GetPassWarning` instead, so the password only ever comes from a terminal."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(prompt)


async def _create_admin_in_database(settings: Settings, email: str, password: str) -> User:
    """Open the database just for this one change, with the API's query timeouts, and close it after."""
    database_engine = create_database_engine(settings.database_url)
    try:
        async with create_database_session_factory(database_engine)() as database_session:
            return await create_admin(database_session, email=email, password=password)
    finally:
        await database_engine.dispose()


def _report_database_error(database_error: sqlalchemy.exc.SQLAlchemyError) -> int:
    """Tell an outage apart from a failed query, which is a bug. Neither prints the error's own message: it can hold row values."""
    # Postgres unreachable, or the connection dropped (possibly after the commit).
    if isinstance(database_error, POSTGRES_CONNECTION_ERRORS) and not is_postgres_query_error(database_error):
        return _fail(
            "Couldn't reach Postgres: check DATABASE_URL and that it's running. "
            "If the connection dropped mid-way, check whether the admin exists before retrying.",
            EXIT_FAILED,
        )

    # A query Postgres refused: logged by type and stack frames, like the API's unexpected errors.
    log.error("admin_creation_failed", exc_info=database_error)
    return _fail("Couldn't create the admin because of a database error (logged above).", EXIT_FAILED)


def _fail(message: str, exit_code: int) -> int:
    print(message, file=sys.stderr)
    return exit_code


class _PasswordProblem(StrEnum):
    """Why a password was refused, as shown to the operator."""

    NOT_GIVEN = "No password given."
    NO_TERMINAL = "create-admin needs a terminal, to ask for the password without showing it."
    WRONG_LENGTH = f"The password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters."
    MISMATCH = "The passwords don't match."


class _PasswordRefusedError(Exception):
    def __init__(self, problem: _PasswordProblem) -> None:
        self.problem = problem
        super().__init__(problem.name)
