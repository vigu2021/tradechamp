"""The `tradechamp` command, for jobs run by hand on the server: `uv run tradechamp create-admin <email>`."""

import argparse
import sys
from collections.abc import Sequence
from getpass import getpass
from typing import Final

import anyio
import sqlalchemy.exc
from pydantic import validate_email

from app.auth.schemas import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.auth.service import create_admin
from app.core.config import Settings, get_settings
from app.core.db import create_database_engine, create_database_session_factory
from app.core.errors.codes import AppError
from app.core.errors.handlers import is_postgres_query_error
from app.core.logging import configure_logging
from app.users.models import User

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_BAD_INPUT: Final = 2
EXIT_INTERRUPTED: Final = 130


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
    """Ask for the password twice, then create the admin. Raises `KeyboardInterrupt` on Ctrl+C at a prompt."""
    password = getpass("Password: ")
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return _fail(f"The password must be {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.", EXIT_BAD_INPUT)
    if getpass("Password (again): ") != password:
        return _fail("The passwords don't match.", EXIT_BAD_INPUT)

    try:
        admin = anyio.run(_create_admin_in_database, settings, command_arguments.email, password)
    except AppError as app_error:
        return _fail(app_error.error_code.default_message, EXIT_FAILED)
    except (sqlalchemy.exc.OperationalError, sqlalchemy.exc.TimeoutError) as database_error:
        if is_postgres_query_error(database_error):
            raise
        return _fail("Can't reach Postgres. Is it running?", EXIT_FAILED)

    print(f"Created admin {admin.id} ({admin.email}).")
    return EXIT_OK


async def _create_admin_in_database(settings: Settings, email: str, password: str) -> User:
    """Open the database just for this one change, with the API's query timeouts, and close it after."""
    database_engine = create_database_engine(settings.database_url)
    try:
        async with create_database_session_factory(database_engine)() as database_session:
            return await create_admin(database_session, email=email, password=password)
    finally:
        await database_engine.dispose()


def _fail(message: str, exit_code: int) -> int:
    print(message, file=sys.stderr)
    return exit_code
