"""Listening to Valkey's channels in a test."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Final

import anyio
import redis.exceptions
from redis.asyncio import Redis

from app.core.channel_listener import ChannelListener, ChannelWatch

ENOUGH_SECONDS: Final = 3


@asynccontextmanager
async def run_channel_listener(valkey_client: Redis) -> AsyncGenerator[ChannelListener]:
    """Already subscribed."""
    channel_listener = ChannelListener(valkey_client)
    async with anyio.create_task_group() as task_group:
        task_group.start_soon(channel_listener.run)
        await wait_until_subscribed(channel_listener)
        yield channel_listener
        task_group.cancel_scope.cancel()


async def wait_until_subscribed(channel_listener: ChannelListener) -> None:
    with anyio.fail_after(ENOUGH_SECONDS):
        while True:
            try:
                with channel_listener.watch():
                    return
            except redis.exceptions.ConnectionError:
                await anyio.sleep(0.005)


async def hear(channel_watch: ChannelWatch) -> dict[str, str]:
    """Waits for the next message. Changing the channels ends a wait too, with nothing."""
    with anyio.fail_after(ENOUGH_SECONDS):
        while True:
            messages = await channel_watch.next_messages(max_wait_seconds=ENOUGH_SECONDS)
            if messages:
                return messages


async def cut_subscriptions(valkey_client: Redis) -> None:
    """Only this folder's: the other folders use the same Valkey."""
    database_number = str(valkey_client.get_connection_kwargs()["db"])
    subscribers = await valkey_client.client_list(_type="pubsub")
    for subscriber in subscribers:
        if subscriber["db"] == database_number:
            await valkey_client.client_kill_filter(_id=subscriber["id"])
