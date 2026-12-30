"""Valkey: the async client, with short timeouts and no automatic retries."""

from typing import Annotated, Final

import anyio
import redis.exceptions
import structlog
from fastapi import Depends, Request
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

VALKEY_TIMEOUT_SECONDS: Final = 2

log = structlog.get_logger()


def create_valkey_client(valkey_url: SecretStr, *, read_timeout_seconds: float = VALKEY_TIMEOUT_SECONDS) -> Redis:
    """Create the client. It connects on the first command. One that waits for something, as `BLPOP` does, needs a
    `read_timeout_seconds` longer than that wait.

    Retries are off (the library's default is 10): with them, an outage would hang a request for
    about 20 s instead of answering 503 in about 2 s, and a retried write could be applied twice.
    """
    return Redis.from_url(
        valkey_url.get_secret_value(),
        socket_connect_timeout=VALKEY_TIMEOUT_SECONDS,
        socket_timeout=read_timeout_seconds,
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


async def get_valkey_client(request: Request) -> Redis:
    """The app's one Valkey client, created when the server starts (see `main.py`)."""
    return request.app.state.valkey_client


ValkeyClient = Annotated[Redis, Depends(get_valkey_client)]
