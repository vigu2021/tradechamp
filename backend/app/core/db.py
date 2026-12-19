"""Postgres: the async SQLAlchemy engine, with timeouts and SQL values kept out of errors and logs."""

from typing import Annotated

from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

CONNECT_TIMEOUT_SECONDS = 5
POOL_CHECKOUT_TIMEOUT_SECONDS = 5


def create_database_engine(database_url: SecretStr) -> AsyncEngine:
    """Create the engine. No connection opens until the first query.

    `hide_parameters` keeps SQL values (emails, password hashes) out of error messages and logs.
    `pool_pre_ping` replaces pooled connections that died, for example after a Postgres restart.
    """
    return create_async_engine(
        database_url.get_secret_value(),
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
        pool_timeout=POOL_CHECKOUT_TIMEOUT_SECONDS,
        pool_pre_ping=True,
        hide_parameters=True,
    )


async def get_database_engine(request: Request) -> AsyncEngine:
    """The app's one engine, created when the server starts (see `main.py`)."""
    return request.app.state.database_engine


DatabaseEngine = Annotated[AsyncEngine, Depends(get_database_engine)]
