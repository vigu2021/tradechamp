"""`tradechamp backfill <symbol> <spot|perp>`: load a coin's price history from Binance."""

import argparse
from datetime import timedelta
from itertools import count
from typing import Final

import anyio
import httpx2
import sqlalchemy.exc
import structlog

from app.cli.command import EXIT_FAILED, EXIT_OK, fail
from app.core.config import Settings, get_settings
from app.core.db import create_database_engine, create_database_session_factory, is_postgres_unavailable
from app.core.errors.codes import AppError
from app.core.logging import configure_logging
from app.market_data.errors import SymbolNotTradingError
from app.market_data.models import Market
from app.market_data.schemas import BackfillRequest, SavedRange
from app.market_data.service import backfill_candles

FIVE_YEARS: Final = timedelta(days=5 * 365)
# About a month of candles, and a line every 13 seconds.
PAGES_PER_PROGRESS_LINE: Final = 50

log = structlog.get_logger()


class Backfill:
    name = "backfill"
    help = "load up to 5 years of a coin's 1-minute candles from Binance; run it again to continue or catch up"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("symbol", help="the coin as Binance names it, such as BTCUSDT")
        parser.add_argument("market", type=Market, choices=list(Market), help="spot, or perp for perpetual futures")

    def run(self, command_arguments: argparse.Namespace) -> int:
        """Load the candles, printing how far it got. Raises `KeyboardInterrupt` on Ctrl+C, and a validation error if
        a setting is missing."""
        settings = get_settings()
        configure_logging(settings.log_format, settings.log_level)

        try:
            saved_range = anyio.run(_backfill_and_show_progress, settings, command_arguments.symbol, command_arguments.market)
        except SymbolNotTradingError as not_trading:
            return fail(f"{not_trading.symbol} isn't trading on Binance (status: {not_trading.status}).", EXIT_FAILED)
        except AppError as app_error:
            return _report_app_error(app_error)
        except sqlalchemy.exc.IntegrityError as refused_page:
            # Postgres's own message names the refused candle and the rule it breaks.
            return fail(f"Stopped: Postgres refused a page of candles, so none of it was saved.\n{refused_page.orig}", EXIT_FAILED)
        except sqlalchemy.exc.SQLAlchemyError as database_error:
            return _report_database_error(database_error)

        if saved_range is None:
            print("Binance has no finished candles for it yet.")
            return EXIT_OK

        print(f"Done. {_describe(saved_range)}")
        return EXIT_OK


async def _backfill_and_show_progress(settings: Settings, symbol: str, market: Market) -> SavedRange | None:
    """Returns everything saved, or None if there is nothing to save yet."""
    request = BackfillRequest(symbol=symbol, market=market, history_length=FIVE_YEARS)
    progress_numbers = count()

    def show_progress(saved_range: SavedRange) -> None:
        if next(progress_numbers) % PAGES_PER_PROGRESS_LINE == 0:
            print(_describe(saved_range), flush=True)

    database_engine = create_database_engine(settings.database_url)
    try:
        async with httpx2.AsyncClient() as http_client:
            database_session_factory = create_database_session_factory(database_engine)
            return await backfill_candles(database_session_factory, http_client, request, show_progress=show_progress)
    finally:
        await database_engine.dispose()


def _describe(saved_range: SavedRange) -> str:
    return f"Saved from {saved_range.oldest_open_time:%Y-%m-%d %H:%M} to {saved_range.newest_open_time:%Y-%m-%d %H:%M} UTC."


def _report_app_error(app_error: AppError) -> int:
    message = app_error.error_code.default_message
    if app_error.retry_after_seconds is not None:
        message = f"Binance refuses our requests for now. Try again in {app_error.retry_after_seconds} seconds."

    return fail(message, EXIT_FAILED)


def _report_database_error(database_error: sqlalchemy.exc.SQLAlchemyError) -> int:
    """Run again, the command continues from the last page it saved, whatever went wrong."""
    if is_postgres_unavailable(database_error):
        return fail("Couldn't reach Postgres: check DATABASE_URL and that it's running, then run this again.", EXIT_FAILED)

    log.error("backfill_failed", exc_info=database_error)
    return fail("Stopped because of a database error (logged above).", EXIT_FAILED)
