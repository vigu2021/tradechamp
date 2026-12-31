"""How the candle worker tells the API "I'm alive", through Valkey."""

from typing import Final

from redis.asyncio import Redis

HEARTBEAT_KEY: Final = "candle_worker:heartbeat"
# The worker renews it once a minute, so one that comes late doesn't look like a crash.
HEARTBEAT_LIFETIME_SECONDS: Final = 120


async def renew_heartbeat(valkey_client: Redis) -> None:
    await valkey_client.set(HEARTBEAT_KEY, 1, ex=HEARTBEAT_LIFETIME_SECONDS)


async def worker_is_running(valkey_client: Redis) -> bool:
    return await valkey_client.exists(HEARTBEAT_KEY) == 1
