"""The `tradechamp` command, for jobs run by hand, such as `uv run tradechamp create-admin <email>`."""

import argparse
import sys
from collections.abc import Sequence
from typing import Final

from app.cli.command import EXIT_INTERRUPTED, Command
from app.cli.create_admin import CreateAdmin
from app.cli.export_openapi import ExportOpenapi
from app.cli.run_candle_worker import RunCandleWorker

COMMANDS: Final[tuple[Command, ...]] = (CreateAdmin(), ExportOpenapi(), RunCandleWorker())


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code, which the `tradechamp` script exits with.

    Bad arguments make argparse print the usage and exit with code 2 (`SystemExit`).
    """
    command_arguments = _build_parser().parse_args(argv)

    try:
        return command_arguments.run(command_arguments)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return EXIT_INTERRUPTED


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tradechamp", description="Tradechamp jobs run by hand.")
    subparsers = parser.add_subparsers(required=True, metavar="command")

    for command in COMMANDS:
        command_parser = subparsers.add_parser(command.name, help=command.help)
        command.add_arguments(command_parser)
        command_parser.set_defaults(run=command.run)

    return parser
