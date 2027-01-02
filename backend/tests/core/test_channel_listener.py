import json
from typing import Final

import pytest
import redis.exceptions
from redis.asyncio import Redis
from redis.asyncio.client import PubSub

from app.core import channel_listener as channel_listener_module
from app.core.channel_listener import ChannelListener, publish
from app.core.config import LogFormat
from app.core.logging import configure_logging
from tests.support.channels import cut_subscriptions, hear, run_channel_listener, wait_until_subscribed

pytestmark = pytest.mark.anyio

# Long enough for a message that should not come.
SHORT_WAIT_SECONDS: Final = 0.1


async def test_everyone_watching_a_channel_hears_it(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    with channel_listener.watch() as first_watch, channel_listener.watch() as second_watch:
        first_watch.set_channels(frozenset({"prices:BTC"}))
        second_watch.set_channels(frozenset({"prices:BTC"}))

        await publish(valkey_client, "prices:BTC", "100")

        assert await hear(first_watch) == {"prices:BTC": "100"}
        assert await hear(second_watch) == {"prices:BTC": "100"}


async def test_a_watch_hears_only_its_own_channels(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    with channel_listener.watch() as channel_watch:
        channel_watch.set_channels(frozenset({"prices:ETH"}))

        await publish(valkey_client, "prices:BTC", "100")
        await publish(valkey_client, "prices:ETH", "200")

        assert await hear(channel_watch) == {"prices:ETH": "200"}


async def test_a_slow_browser_gets_only_the_newest_message(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    with channel_listener.watch() as slow_watch, channel_listener.watch() as last_watch:
        slow_watch.set_channels(frozenset({"prices:BTC"}))
        last_watch.set_channels(frozenset({"last"}))

        for price in ("100", "101", "102"):
            await publish(valkey_client, "prices:BTC", price)
        await publish(valkey_client, "last", "")
        await hear(last_watch)

        assert await hear(slow_watch) == {"prices:BTC": "102"}
        assert await slow_watch.next_messages(max_wait_seconds=SHORT_WAIT_SECONDS) == {}


async def test_changing_channels_drops_what_came_for_the_old_one(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    with channel_listener.watch() as channel_watch, channel_listener.watch() as last_watch:
        channel_watch.set_channels(frozenset({"prices:BTC"}))
        last_watch.set_channels(frozenset({"last"}))
        await publish(valkey_client, "prices:BTC", "100")
        await publish(valkey_client, "last", "")
        await hear(last_watch)

        channel_watch.set_channels(frozenset({"prices:ETH"}))

        assert await channel_watch.next_messages(max_wait_seconds=SHORT_WAIT_SECONDS) == {}


async def test_a_watch_that_ended_is_forgotten(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    with channel_listener.watch() as open_watch:
        open_watch.set_channels(frozenset({"prices:BTC"}))
        with channel_listener.watch() as ended_watch:
            ended_watch.set_channels(frozenset({"prices:BTC"}))

        await publish(valkey_client, "prices:BTC", "100")

        assert await hear(open_watch) == {"prices:BTC": "100"}
        assert await ended_watch.next_messages(max_wait_seconds=SHORT_WAIT_SECONDS) == {}


async def test_another_database_number_is_not_heard(channel_listener: ChannelListener, valkey_client: Redis) -> None:
    """Valkey's channels ignore it, and the folders of this repo share one Valkey."""
    with channel_listener.watch() as channel_watch:
        channel_watch.set_channels(frozenset({"prices:BTC", "last"}))

        await valkey_client.publish("db99:prices:BTC", "from another folder")
        await publish(valkey_client, "last", "")

        assert await hear(channel_watch) == {"last": ""}


async def test_a_lost_connection_ends_every_watch_and_then_it_listens_again(
    channel_listener: ChannelListener, valkey_client: Redis, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(channel_listener_module, "RETRY_WAITS_SECONDS", (0.05,))
    configure_logging(LogFormat.JSON, "INFO")
    with channel_listener.watch() as channel_watch:
        await cut_subscriptions(valkey_client)

        with pytest.raises(redis.exceptions.ConnectionError):
            await hear(channel_watch)
        with pytest.raises(redis.exceptions.ConnectionError), channel_listener.watch():
            pass

    await wait_until_subscribed(channel_listener)
    with channel_listener.watch() as new_watch:
        new_watch.set_channels(frozenset({"prices:BTC"}))
        await publish(valkey_client, "prices:BTC", "100")
        assert await hear(new_watch) == {"prices:BTC": "100"}
    log_entries = [json.loads(log_line) for log_line in capsys.readouterr().err.splitlines()]
    assert [log_entry["event"] for log_entry in log_entries] == ["channels_lost", "channels_found_again"]
    assert log_entries[-1]["lost_seconds"] == 0


async def test_a_refused_subscription_is_tried_again(valkey_client: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valkey answers, so it isn't a lost connection."""
    monkeypatch.setattr(channel_listener_module, "RETRY_WAITS_SECONDS", (0.05,))
    refusals = [redis.exceptions.NoPermissionError()]
    subscribe = PubSub.psubscribe

    async def refuse_once(subscription: PubSub, pattern: str) -> None:
        if refusals:
            raise refusals.pop()
        await subscribe(subscription, pattern)

    monkeypatch.setattr(PubSub, "psubscribe", refuse_once)

    async with run_channel_listener(valkey_client):
        assert refusals == []


async def test_silence_is_no_problem_while_valkey_answers(valkey_client: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(channel_listener_module, "SILENCE_BEFORE_PING_SECONDS", 0.01)
    monkeypatch.setattr(channel_listener_module, "PING_ANSWER_SECONDS", 0.3)
    async with run_channel_listener(valkey_client) as listener:
        with listener.watch() as channel_watch:
            channel_watch.set_channels(frozenset({"prices:BTC"}))
            assert await channel_watch.next_messages(max_wait_seconds=0.5) == {}

            await publish(valkey_client, "prices:BTC", "100")

            assert await hear(channel_watch) == {"prices:BTC": "100"}


async def test_a_connection_that_no_longer_answers_is_given_up(valkey_client: Redis, monkeypatch: pytest.MonkeyPatch) -> None:
    async def send_nothing(_subscription: PubSub) -> None:
        """A ping that never arrives."""

    monkeypatch.setattr(channel_listener_module, "SILENCE_BEFORE_PING_SECONDS", 0.01)
    monkeypatch.setattr(channel_listener_module, "PING_ANSWER_SECONDS", 0.01)
    monkeypatch.setattr(PubSub, "ping", send_nothing)
    async with run_channel_listener(valkey_client) as listener:
        with listener.watch() as channel_watch, pytest.raises(redis.exceptions.ConnectionError):
            await hear(channel_watch)
