"""What the API and the candle worker tell each other through Valkey: "I'm alive", and "this instrument was just added".

Losing either is harmless. Postgres knows which instruments to follow, and the worker reads it every minute.
"""

from typing import Final

from redis.asyncio import Redis

HEARTBEAT_KEY: Final = "candle_worker:heartbeat"
# The worker renews it once a minute, so one that comes late doesn't look like a crash.
HEARTBEAT_LIFETIME_SECONDS: Final = 120

# A list, unlike a published message, still has the ID if the worker was just restarting.
ADDED_INSTRUMENTS_KEY: Final = "candle_worker:added_instruments"
ADDED_INSTRUMENTS_LIFETIME_SECONDS: Final = 120
MAX_WAIT_SECONDS: Final = 60


async def renew_heartbeat(valkey_client: Redis) -> None:
    await valkey_client.set(HEARTBEAT_KEY, 1, ex=HEARTBEAT_LIFETIME_SECONDS)


async def worker_is_running(valkey_client: Redis) -> bool:
    return await valkey_client.exists(HEARTBEAT_KEY) == 1


async def announce_added_instrument(valkey_client: Redis, instrument_id: int) -> None:
    async with valkey_client.pipeline(transaction=True) as pipeline:
        pipeline.rpush(ADDED_INSTRUMENTS_KEY, instrument_id)
        pipeline.expire(ADDED_INSTRUMENTS_KEY, ADDED_INSTRUMENTS_LIFETIME_SECONDS)
        await pipeline.execute()


async def wait_for_added_instrument(waiting_valkey_client: Redis) -> int | None:
    """The ID of an added instrument, or None if there was none for `MAX_WAIT_SECONDS`.

    The client's read timeout has to be longer than that.
    """
    popped = await waiting_valkey_client.blpop([ADDED_INSTRUMENTS_KEY], timeout=MAX_WAIT_SECONDS)
    if popped is None:
        return None

    _key, instrument_id = popped
    return int(instrument_id)
