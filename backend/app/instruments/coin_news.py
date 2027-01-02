"""Tells whoever shows the coins that something about them changed: one was added, removed or saved further."""

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.channel_listener import publish
from app.instruments.types import COINS_CHANGED_CHANNEL

log = structlog.get_logger()


async def publish_coins_changed(valkey_client: Redis) -> None:
    """Call it after the commit. The message is empty: whoever hears it reads Postgres.

    A failure is only logged, since the change itself is saved already. Open charts look again once a minute anyway.
    """
    try:
        await publish(valkey_client, COINS_CHANGED_CHANNEL, "")
    except RedisError:
        log.exception("coins_changed_not_sent")
