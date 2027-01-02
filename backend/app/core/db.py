"""Postgres: the async SQLAlchemy engine (timeouts, SQL values kept out of errors and logs) and telling "unavailable" from failed queries."""

import enum
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, ClassVar, Final

import anyio
import psycopg
import psycopg.errors
import sqlalchemy.exc
import structlog
from fastapi import Depends, Request
from pydantic import SecretStr
from sqlalchemy import Enum, MetaData, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from starlette.requests import HTTPConnection

CONNECT_TIMEOUT_SECONDS: Final = 5
POOL_CHECKOUT_TIMEOUT_SECONDS: Final = 5
QUERY_TIMEOUTS_MS: Final = {"statement_timeout": 5000, "lock_timeout": 2000, "idle_in_transaction_session_timeout": 10_000}
QUERY_TIMEOUT_OPTIONS: Final = " ".join(f"-c {setting}={milliseconds}" for setting, milliseconds in QUERY_TIMEOUTS_MS.items())
UTC_OPTION: Final = "-c timezone=UTC"
CONSTRAINT_NAMING_CONVENTION: Final = {
    "pk": "%(table_name)s_pkey",
    "uq": "%(table_name)s_%(column_0_N_name)s_key",
    "ix": "%(table_name)s_%(column_0_N_name)s_idx",
    "fk": "%(table_name)s_%(column_0_N_name)s_fkey",
    "ck": "%(table_name)s_%(constraint_name)s_check",
}
POSTGRES_OUTAGE_ERRORS: Final = (
    psycopg.errors.ConnectionException,
    psycopg.errors.SqlclientUnableToEstablishSqlconnection,
    psycopg.errors.ConnectionDoesNotExist,
    psycopg.errors.SqlserverRejectedEstablishmentOfSqlconnection,
    psycopg.errors.ConnectionFailure,
    psycopg.errors.TransactionResolutionUnknown,
    psycopg.errors.ProtocolViolation,
    psycopg.errors.TooManyConnections,
    psycopg.errors.AdminShutdown,
    psycopg.errors.CrashShutdown,
    psycopg.errors.CannotConnectNow,
)


log = structlog.get_logger()


def create_database_engine(database_url: SecretStr, *, with_query_timeouts: bool = True) -> AsyncEngine:
    """Create the engine. No connection opens until the first query.

    With query timeouts (the default), each connection is opened with limits on how long a statement may run, how
    long it may wait for a lock, and how long a transaction may sit idle (Postgres then ends it, releasing its locks),
    so one stuck request can't hold a pooled connection or a lock for long. Migrations turn them off: rebuilding a
    table can rightly take minutes.

    Postgres returns times in the connection's time zone, so it is always UTC, whatever the server's own setting.

    `hide_parameters` keeps SQL values (emails, password hashes) out of error messages and logs.
    `pool_pre_ping` replaces pooled connections that died, for example after a Postgres restart.
    """
    options = f"{UTC_OPTION} {QUERY_TIMEOUT_OPTIONS}" if with_query_timeouts else UTC_OPTION

    return create_async_engine(
        database_url.get_secret_value(),
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS, "options": options},
        pool_timeout=POOL_CHECKOUT_TIMEOUT_SECONDS,
        pool_pre_ping=True,
        hide_parameters=True,
    )


@asynccontextmanager
async def open_database_engine(database_url: SecretStr, *, with_query_timeouts: bool = True) -> AsyncGenerator[AsyncEngine]:
    """`create_database_engine`, closed at the end."""
    database_engine = create_database_engine(database_url, with_query_timeouts=with_query_timeouts)
    try:
        yield database_engine
    finally:
        await database_engine.dispose()


async def postgres_is_reachable(database_engine: AsyncEngine, *, timeout_seconds: float) -> bool:
    """Whether `SELECT 1` answers within the timeout. When it doesn't, only the exception type is logged."""
    try:
        with anyio.fail_after(timeout_seconds):
            async with database_engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except (sqlalchemy.exc.OperationalError, sqlalchemy.exc.TimeoutError, TimeoutError) as exception:
        log.warning("store_check_failed", store="postgres", exception_type=type(exception).__name__)
        return False
    return True


async def get_database_engine(request: Request) -> AsyncEngine:
    """The app's one engine, created when the server starts (see `main.py`)."""
    return request.app.state.database_engine


def create_database_session_factory(database_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """The factory for per-request sessions.

    `expire_on_commit=False` keeps loaded rows readable after a commit; otherwise reading `user.id` after
    signup's commit would try to reload it, which fails in async code.
    """
    return async_sessionmaker(database_engine, expire_on_commit=False)


async def get_database_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session for this request. Code commits it explicitly; anything not committed is rolled back at the end."""
    async with request.app.state.database_session_factory() as database_session:
        yield database_session


async def get_database_session_factory(connection: HTTPConnection) -> async_sessionmaker[AsyncSession]:
    """The app's session factory, for code that needs a short session of its own, apart from the request's."""
    return connection.app.state.database_session_factory


def is_postgres_unavailable(exception: Exception) -> bool:
    """Postgres can't serve this request right now, so retrying shortly may work: it couldn't be reached, the
    connection dropped (an outage), or every pooled connection stayed busy (our own overload, with Postgres fine).

    An error Postgres answered with (a deadlock, a cancelled query, a broken constraint) is not unavailability: it's a
    bug in how we use it, told apart by its SQLSTATE code.
    """
    if isinstance(exception, sqlalchemy.exc.TimeoutError):
        return True

    # Only an OperationalError can mean the connection failed.
    if not isinstance(exception, sqlalchemy.exc.OperationalError):
        return False

    # Postgres never answered (no SQLSTATE), or answered with a connection-failure code.
    return postgres_sqlstate(exception) is None or isinstance(exception.orig, POSTGRES_OUTAGE_ERRORS)


def postgres_sqlstate(exception: Exception) -> str | None:
    """Postgres's five-character error code (`40P01` deadlock, `57014` cancelled), from the driver error SQLAlchemy
    wraps. None for any other exception, or when Postgres never answered (a refused connection)."""
    driver_error = getattr(exception, "orig", None)
    if isinstance(driver_error, psycopg.Error):
        return driver_error.sqlstate
    return None


class Base(DeclarativeBase):
    """Base for every table model, in `app/<feature>/models.py`. Each model is also listed in `app/models.py`.

    Constraints and indexes are named by `CONSTRAINT_NAMING_CONVENTION`, in Postgres's own style (`users_pkey`,
    `users_email_key`), so migrations can always find them by name to change or drop them. Never change the
    convention: migrations compute enum CHECK names from it when they run, so a change would give new databases
    different names than existing ones.

    A column typed with a Python enum (`role: Mapped[Role]`) is a `VARCHAR` with no length limit (the same as `text`
    in Postgres) holding the members' values, with a CHECK allowing only those values. Not a native Postgres enum,
    whose values are hard to change. The CHECK is named after the enum class (`Role` gives `users_role_check`), so
    two columns of the same enum in one table each need their own name: `mapped_column(Enum(Role, name="..."))`.
    """

    metadata = MetaData(naming_convention=CONSTRAINT_NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[type, Enum]] = {
        enum.Enum: Enum(
            enum.Enum,
            native_enum=False,
            length=None,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        )
    }


DatabaseEngine = Annotated[AsyncEngine, Depends(get_database_engine)]
DatabaseSession = Annotated[AsyncSession, Depends(get_database_session)]
DatabaseSessionFactory = Annotated[async_sessionmaker[AsyncSession], Depends(get_database_session_factory)]
