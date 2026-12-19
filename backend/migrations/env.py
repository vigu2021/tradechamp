"""Alembic's entry point: runs migrations on Postgres through the app's own engine and settings.

The URL is `DATABASE_URL` (environment or `backend/.env`), unless the caller passes one in
`config.attributes["database_url"]`, as the tests do with the test database.
"""

import asyncio
from typing import Final

from alembic import context
from pydantic import SecretStr
from sqlalchemy.engine import Connection

from app.core.config import get_settings
from app.core.db import create_database_engine
from app.core.logging import configure_logging
from app.models import Base

DATABASE_URL_ATTRIBUTE: Final = "database_url"


def run_migrations() -> None:
    """Run the requested migrations. From the command line, the URL and the log setup come from the settings."""
    database_url: SecretStr | None = context.config.attributes.get(DATABASE_URL_ATTRIBUTE)
    if database_url is None:
        settings = get_settings()
        configure_logging(settings.log_format, settings.log_level)
        database_url = settings.database_url
    asyncio.run(_run_migrations_async(database_url))


async def _run_migrations_async(database_url: SecretStr) -> None:
    database_engine = create_database_engine(database_url, with_query_timeouts=False)
    try:
        async with database_engine.connect() as connection:
            await connection.run_sync(_run_migrations_on)
    finally:
        await database_engine.dispose()


def _run_migrations_on(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


run_migrations()
