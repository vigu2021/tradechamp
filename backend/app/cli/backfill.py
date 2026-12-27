"""`tradechamp backfill <symbol> <spot|perp>`: load a coin's price history from Binance."""

import argparse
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
from app.market_data.schemas import ImpossibleCandleError, SavedRange
from app.market_data.service import backfill_last_five_years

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
        except ImpossibleCandleError as impossible_candle:
            return _report_impossible_candle(impossible_candle)
        except sqlalchemy.exc.SQLAlchemyError as database_error:
            return _report_database_error(database_error)

        if saved_range is None:
            print("Binance has no finished candles for it yet.")
            return EXIT_OK

        print(f"Done. {_describe(saved_range)}")
        return EXIT_OK


async def _backfill_and_show_progress(settings: Settings, symbol: str, market: Market) -> SavedRange | None:
    """Returns everything saved, or None if there is nothing to save yet."""
    saved_range = None
    page_count = 0

    database_engine = create_database_engine(settings.database_url)
    try:
        async with httpx2.AsyncClient() as http_client:
            database_session_factory = create_database_session_factory(database_engine)
            saved_ranges = backfill_last_five_years(database_session_factory, http_client, symbol=symbol, market=market)

            async for saved_range in saved_ranges:
                if page_count % PAGES_PER_PROGRESS_LINE == 0:
                    print(_describe(saved_range), flush=True)
                page_count += 1
    finally:
        await database_engine.dispose()

    return saved_range


def _describe(saved_range: SavedRange) -> str:
    return f"Saved from {saved_range.oldest_open_time:%Y-%m-%d %H:%M} to {saved_range.newest_open_time:%Y-%m-%d %H:%M} UTC."


def _report_app_error(app_error: AppError) -> int:
    message = app_error.error_code.default_message
    if app_error.retry_after_seconds is not None:
        message = f"Binance refuses our requests for now. Try again in {app_error.retry_after_seconds} seconds."

    return fail(message, EXIT_FAILED)


def _report_impossible_candle(impossible_candle: ImpossibleCandleError) -> int:
    return fail(
        f"Stopped: Binance's candle of {impossible_candle.open_time:%Y-%m-%d %H:%M} UTC is impossible, such as a high below its close. "
        "Its page wasn't saved.",
        EXIT_FAILED,
    )


def _report_database_error(database_error: sqlalchemy.exc.SQLAlchemyError) -> int:
    """Run again, the command continues from the last page it saved, whatever went wrong."""
    if is_postgres_unavailable(database_error):
        return fail("Couldn't reach Postgres: check DATABASE_URL and that it's running, then run this again.", EXIT_FAILED)

    log.error("backfill_failed", exc_info=database_error)
    return fail("Stopped because of a database error (logged above).", EXIT_FAILED)
