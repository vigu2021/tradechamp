"""`tradechamp run-candle-worker`: keep every coin's candles up to date and send its live prices, until it is stopped."""

import argparse
from typing import override

import anyio
import httpx2

from app.cli.command import EXIT_OK, Command
from app.core.config import Settings, get_settings
from app.core.db import create_database_session_factory, open_database_engine
from app.core.logging import configure_logging
from app.core.valkey import create_valkey_client
from app.instruments.jobs import run_candle_jobs


class RunCandleWorker(Command):
    name = "run-candle-worker"
    help = "load new coins and save every coin's new candles once a minute, and send live prices, until it is stopped"

    @override
    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        """It takes none."""

    @override
    def run(self, command_arguments: argparse.Namespace) -> int:
        """Raises `KeyboardInterrupt` on Ctrl+C, and a validation error if a setting is missing."""
        settings = get_settings()
        configure_logging(settings.log_format, settings.log_level)
        anyio.run(_run_candle_worker, settings)
        return EXIT_OK


async def _run_candle_worker(settings: Settings) -> None:
    async with (
        open_database_engine(settings.database_url) as database_engine,
        create_valkey_client(settings.valkey_url) as valkey_client,
        httpx2.AsyncClient() as http_client,
    ):
        await run_candle_jobs(create_database_session_factory(database_engine), http_client, valkey_client)
