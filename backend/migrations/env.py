"""Alembic's entry point: runs migrations on Postgres through the app's own engine and settings.

The URL is `DATABASE_URL` (environment or `backend/.env`), unless the caller passes one in
`config.attributes["database_url"]`, as the tests do with the test database.
"""

import asyncio
import logging

from alembic import context
from pydantic import SecretStr
from sqlalchemy.engine import Connection

from app.core.config import get_settings
from app.core.db import create_database_engine
from app.core.logging import configure_logging

DATABASE_URL_ATTRIBUTE = "database_url"


def run_migrations() -> None:
    """Run the requested migrations, logging like the app when run from the command line."""
    if not logging.getLogger().handlers:
        settings = get_settings()
        configure_logging(settings.log_format, settings.log_level)
    asyncio.run(_run_migrations_async())


async def _run_migrations_async() -> None:
    database_engine = create_database_engine(_database_url())
    try:
        async with database_engine.connect() as connection:
            await connection.run_sync(_run_migrations_on)
    finally:
        await database_engine.dispose()


def _database_url() -> SecretStr:
    database_url: SecretStr | None = context.config.attributes.get(DATABASE_URL_ATTRIBUTE)
    return database_url or get_settings().database_url


def _run_migrations_on(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


run_migrations()
