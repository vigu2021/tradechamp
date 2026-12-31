"""`tradechamp run-candle-worker`: keep every coin's candles up to date, until it is stopped."""

import argparse
from contextlib import AsyncExitStack
from typing import Final, override

import anyio
import httpx2

from app.cli.command import EXIT_OK, Command
from app.core.config import Settings, get_settings
from app.core.db import create_database_engine, create_database_session_factory
from app.core.logging import configure_logging
from app.core.valkey import create_valkey_client
from app.market_data.jobs import CandleWorker

# Longer than the worker waits for one added coin.
WAITING_READ_TIMEOUT_SECONDS: Final = 70


class RunCandleWorker(Command):
    name = "run-candle-worker"
    help = "load new coins and save every coin's new candles once a minute, until it is stopped"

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
    """Each store's close is registered as soon as it exists, so it runs even if a later step fails."""
    async with AsyncExitStack() as close_on_exit:
        database_engine = create_database_engine(settings.database_url)
        close_on_exit.push_async_callback(database_engine.dispose)

        valkey_client = create_valkey_client(settings.valkey_url)
        close_on_exit.push_async_callback(valkey_client.aclose)

        waiting_valkey_client = create_valkey_client(settings.valkey_url, read_timeout_seconds=WAITING_READ_TIMEOUT_SECONDS)
        close_on_exit.push_async_callback(waiting_valkey_client.aclose)

        http_client = await close_on_exit.enter_async_context(httpx2.AsyncClient())

        database_session_factory = create_database_session_factory(database_engine)
        await CandleWorker(database_session_factory, http_client, valkey_client, waiting_valkey_client).run()
