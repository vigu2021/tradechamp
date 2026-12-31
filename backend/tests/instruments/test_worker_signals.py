import pytest
from redis.asyncio import Redis

from app.instruments.worker_signals import renew_heartbeat, worker_is_running

pytestmark = pytest.mark.anyio


async def test_the_worker_counts_as_running_until_its_heartbeat_expires(valkey_client: Redis) -> None:
    assert not await worker_is_running(valkey_client)

    await renew_heartbeat(valkey_client)

    assert await worker_is_running(valkey_client)
    assert 60 < await valkey_client.ttl("candle_worker:heartbeat") <= 120
