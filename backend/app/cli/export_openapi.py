"""`tradechamp export-openapi [--output PATH]`: write the API's OpenAPI schema, which the web generates its types from."""

import argparse
import json
from pathlib import Path
from typing import Final

from pydantic import SecretStr

from app.cli.command import EXIT_FAILED, EXIT_OK, Command, fail
from app.core.config import Settings
from app.main import build_api

SCHEMA_ONLY_WEB_ORIGIN: Final = "http://localhost"
SCHEMA_ONLY_STORE_URL: Final = SecretStr("unused://schema-only")


class ExportOpenapi(Command):
    name = "export-openapi"
    help = "write the API's OpenAPI schema, which the web generates its types from"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--output", type=Path, default=Path("openapi.json"), help="where to write it (default: openapi.json here)")

    def run(self, command_arguments: argparse.Namespace) -> int:
        """Write the schema with sorted keys and a trailing newline, so it only changes when the API does."""
        schema = build_api(_schema_only_settings()).openapi()
        try:
            command_arguments.output.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        except OSError as write_error:
            return fail(f"Couldn't write {command_arguments.output}: {write_error.strerror}.", EXIT_FAILED)

        print(f"Wrote {command_arguments.output}.")
        return EXIT_OK


def _schema_only_settings() -> Settings:
    """Settings for building the app without running it. `model_construct` skips `.env`, environment variables and
    validation on purpose: the schema needs none of them, and the placeholders are only read by the lifespan, which
    never runs here. So exporting works on any machine, with or without a `.env`."""
    return Settings.model_construct(web_origin=SCHEMA_ONLY_WEB_ORIGIN, database_url=SCHEMA_ONLY_STORE_URL, valkey_url=SCHEMA_ONLY_STORE_URL)
