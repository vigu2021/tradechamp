import pytest
from redis.asyncio import Redis

from app.instruments.worker_signals import announce_added_instrument, renew_heartbeat, wait_for_added_instrument, worker_is_running

pytestmark = pytest.mark.anyio


async def test_the_worker_counts_as_running_until_its_heartbeat_expires(valkey_client: Redis) -> None:
    assert not await worker_is_running(valkey_client)

    await renew_heartbeat(valkey_client)

    assert await worker_is_running(valkey_client)
    assert 60 < await valkey_client.ttl("candle_worker:heartbeat") <= 120


async def test_added_instruments_arrive_in_order_also_when_nobody_was_waiting(valkey_client: Redis) -> None:
    await announce_added_instrument(valkey_client, 7)
    await announce_added_instrument(valkey_client, 8)
    assert 0 < await valkey_client.ttl("candle_worker:added_instruments") <= 120

    assert [await wait_for_added_instrument(valkey_client) for _ in range(2)] == [7, 8]


async def test_waiting_in_vain_gives_nothing(valkey_client: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.instruments.worker_signals.MAX_WAIT_SECONDS", 0.01)

    assert await wait_for_added_instrument(valkey_client) is None
