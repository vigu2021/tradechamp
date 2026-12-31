"""Empty the end-to-end tests' own stores and add one account and one coin with candles: `uv run python -m tests.e2e.reset`.

Playwright runs it before each run, with `DATABASE_URL` and `VALKEY_URL` set (`web/playwright.config.ts`). It lives
with the tests, not in `app/`, so the deployed app never has a command that wipes data.
"""

from datetime import UTC, datetime, timedelta
from typing import Final

import anyio
from alembic import command
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password
from app.candles.crud import insert_candles_unless_they_exist
from app.candles.types import MinuteCandle
from app.core.config import Settings
from app.core.db import create_database_engine, create_database_session_factory
from app.core.time import to_utc
from app.core.valkey import create_valkey_client
from app.instruments.crud import insert_or_reactivate_instrument_unless_active, update_instrument_to_ready
from app.instruments.models import Market
from app.models import Base
from app.users.models import Role
from app.users.service import create_user
from tests.support.helpers import (
    MAIN_FOLDER_SLOT,
    REPO_FOLDER,
    alembic_config_for,
    refuse_a_valkey_that_saves_to_disk,
    refuse_unsafe_stores,
    worktree_slot,
)
from tests.support.minute_candles import minute_candle

# Also in web/e2e/auth.spec.ts and chart.spec.ts, which log in with them.
ACCOUNT_EMAIL: Final = "bob@example.com"
ACCOUNT_PASSWORD: Final = "correct horse battery"

# Enough 1-minute candles to drag back through many of the web's blocks of 1000.
COIN_SYMBOL: Final = "BTCUSDT"
COIN_MINUTES: Final = 14 * 24 * 60
MINUTES_PER_INSERT: Final = 5000


def main() -> None:
    """Check both stores before touching either. Raises `ValueError` or `RuntimeError` if one may not be wiped."""
    # Every folder shares this database, which is never rebuilt: one branch's migration would break the next one's run.
    if worktree_slot(REPO_FOLDER) != MAIN_FOLDER_SLOT:
        message = "End-to-end tests don't run in a worktree: run them in the main folder, or let CI run them"
        raise ValueError(message)

    settings = Settings()
    refuse_unsafe_stores(settings, env_prefix="", database_name="tradechamp_e2e", valkey_database=1)
    anyio.run(_check_valkey, settings)

    # Migrating starts an event loop of its own, so it can't run inside the async steps.
    command.upgrade(alembic_config_for(settings.database_url), "head")
    anyio.run(_empty_valkey, settings)
    anyio.run(_leave_one_account, settings)


async def _check_valkey(settings: Settings) -> None:
    async with create_valkey_client(settings.valkey_url) as valkey_client:
        await refuse_a_valkey_that_saves_to_disk(valkey_client)


async def _empty_valkey(settings: Settings) -> None:
    async with create_valkey_client(settings.valkey_url) as valkey_client:
        await valkey_client.flushdb()


async def _leave_one_account(settings: Settings) -> None:
    """Empty every table, then add the account and a coin directly: a signup would use up one of the few allowed per IP."""
    password_hash = await hash_password(ACCOUNT_PASSWORD)
    database_engine = create_database_engine(settings.database_url)
    try:
        async with create_database_session_factory(database_engine)() as database_session:
            for table in reversed(Base.metadata.sorted_tables):
                await database_session.execute(table.delete())
            await create_user(database_session, email=ACCOUNT_EMAIL, password_hash=password_hash, role=Role.VIEWER)
            await _add_coin(database_session)
            await database_session.commit()
    finally:
        await database_engine.dispose()


async def _add_coin(database_session: AsyncSession) -> None:
    instrument_id = await insert_or_reactivate_instrument_unless_active(
        database_session, symbol=COIN_SYMBOL, base_asset="BTC", quote_asset="USDT", market=Market.PERP
    )
    if instrument_id is None:
        message = f"{COIN_SYMBOL} is still there: the tables weren't emptied"
        raise RuntimeError(message)

    candles = _candles_until_now()
    for start in range(0, COIN_MINUTES, MINUTES_PER_INSERT):
        await insert_candles_unless_they_exist(database_session, instrument_id, candles[start : start + MINUTES_PER_INSERT])
    # No worker runs in these tests, and the chart only shows a coin that is ready.
    await update_instrument_to_ready(database_session, instrument_id)


def _candles_until_now() -> list[MinuteCandle]:
    """A price that climbs and falls in waves of 200 minutes."""
    this_minute = datetime.now(UTC).replace(second=0, microsecond=0)
    first_open_time = this_minute - timedelta(minutes=COIN_MINUTES)
    return [
        minute_candle(to_utc(first_open_time + timedelta(minutes=minute)), price=1000 + abs(minute % 200 - 100))
        for minute in range(COIN_MINUTES)
    ]


if __name__ == "__main__":
    main()
