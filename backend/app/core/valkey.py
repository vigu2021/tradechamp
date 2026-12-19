"""Valkey: the async client, with short timeouts and no automatic retries."""

from typing import Annotated, Final

from fastapi import Depends, Request
from pydantic import SecretStr
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

VALKEY_TIMEOUT_SECONDS: Final = 2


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


async def get_valkey_client(request: Request) -> Redis:
    """The app's one Valkey client, created when the server starts (see `main.py`)."""
    return request.app.state.valkey_client


ValkeyClient = Annotated[Redis, Depends(get_valkey_client)]
