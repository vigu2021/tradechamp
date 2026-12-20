"""`tradechamp create-admin <email>`: create an admin account, asking for the password at the terminal."""

import argparse
import warnings
from enum import StrEnum
from getpass import GetPassWarning, getpass

import anyio
import sqlalchemy.exc
import structlog
from pydantic import validate_email

from app.auth.schemas import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.auth.service import create_admin
from app.cli.command import EXIT_BAD_INPUT, EXIT_FAILED, EXIT_OK, fail
from app.core.config import Settings, get_settings
from app.core.db import create_database_engine, create_database_session_factory, is_postgres_unavailable
from app.core.errors.codes import AppError
from app.core.logging import configure_logging
from app.users.models import User

log = structlog.get_logger()


class CreateAdmin:
    name = "create-admin"
    help = "create an admin account (asks for the password)"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("email", type=_email_argument, help="the new admin's email; it must not have an account yet")

    def run(self, command_arguments: argparse.Namespace) -> int:
        """Ask for the password twice, then create the admin. Raises `KeyboardInterrupt` on Ctrl+C, and a validation
        error if a setting is missing."""
        settings = get_settings()
        configure_logging(settings.log_format, settings.log_level)

        try:
            password = _read_new_password()
        except _PasswordRefusedError as refused:
            return fail(refused.problem, EXIT_BAD_INPUT)

        try:
            admin = anyio.run(_create_admin_in_database, settings, command_arguments.email, password)
        except AppError as app_error:
            return fail(app_error.error_code.default_message, EXIT_FAILED)
        except sqlalchemy.exc.SQLAlchemyError as database_error:
            return _report_database_error(database_error)

        print(f"Created admin {admin.id} ({admin.email}).")
        return EXIT_OK


def _email_argument(value: str) -> str:
    """Check an email with the same validator as signup's `EmailStr`, so the command can't create an account signup would refuse."""
    try:
        _display_name, email = validate_email(value)
    except ValueError:
        message = "not a valid email address"
        raise argparse.ArgumentTypeError(message) from None
    return email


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
    """Tell Postgres being unavailable apart from a failed query, which is a bug. Neither prints the error's own message: it can hold row values."""
    # Postgres unreachable, or the connection dropped (possibly after the commit).
    if is_postgres_unavailable(database_error):
        return fail(
            "Couldn't reach Postgres: check DATABASE_URL and that it's running. "
            "If the connection dropped mid-way, check whether the admin exists before retrying.",
            EXIT_FAILED,
        )

    # A query Postgres refused: logged by type and stack frames, like the API's unexpected errors.
    log.error("admin_creation_failed", exc_info=database_error)
    return fail("Couldn't create the admin because of a database error (logged above).", EXIT_FAILED)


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
