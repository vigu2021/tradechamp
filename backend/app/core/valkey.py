"""Valkey: the async client, with short timeouts and no automatic retries."""

from typing import Annotated, Final

import anyio
import redis.exceptions
import structlog
from fastapi import Depends
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from starlette.requests import HTTPConnection

VALKEY_TIMEOUT_SECONDS: Final = 2

log = structlog.get_logger()


def create_valkey_client(valkey_url: SecretStr) -> Redis:
    """Create the client. It connects on the first command.

    Retries are off (the library's default is 10): with them, an outage would hang a request for
    about 20 s instead of answering 503 in about 2 s, and a retried write could be applied twice.
    """
    return Redis.from_url(
        valkey_url.get_secret_value(),
        socket_connect_timeout=VALKEY_TIMEOUT_SECONDS,
        socket_timeout=VALKEY_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), retries=0),
        decode_responses=True,
    )


async def valkey_is_reachable(valkey_client: Redis, *, timeout_seconds: float) -> bool:
    """Whether `PING` answers within the timeout. When it doesn't, only the exception type is logged."""
    try:
        with anyio.fail_after(timeout_seconds):
            await valkey_client.ping()
    except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError, TimeoutError) as exception:
        log.warning("store_check_failed", store="valkey", exception_type=type(exception).__name__)
        return False
    return True


def is_valkey_unavailable(exception: Exception) -> bool:
    """Valkey couldn't be reached or didn't answer in time."""
    return isinstance(exception, redis.exceptions.ConnectionError | redis.exceptions.TimeoutError)


async def get_valkey_client(connection: HTTPConnection) -> Redis:
    """The app's one Valkey client, created when the server starts (see `main.py`)."""
    return connection.app.state.valkey_client


ValkeyClient = Annotated[Redis, Depends(get_valkey_client)]
