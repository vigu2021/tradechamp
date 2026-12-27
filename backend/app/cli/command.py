"""What every command shares: the shape it must have, its exit codes, and how it reports a failure."""

import argparse
import sys
from abc import abstractmethod
from typing import Final, Protocol

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_BAD_INPUT: Final = 2
EXIT_INTERRUPTED: Final = 130


class Command(Protocol):
    """One `tradechamp` subcommand. Each command inherits from this and sets `name` and `help` as plain class values.

    They are abstract properties here because a plain `name: str` could be forgotten without an error."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def help(self) -> str: ...

    @abstractmethod
    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        """Declare the command's arguments on its subparser."""

    @abstractmethod
    def run(self, command_arguments: argparse.Namespace) -> int:
        """Carry out the command and return its exit code."""


def fail(message: str, exit_code: int) -> int:
    """Print the message for the operator and return the exit code to stop with."""
    print(message, file=sys.stderr)
    return exit_code
