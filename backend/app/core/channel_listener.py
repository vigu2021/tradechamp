"""Messages between our programs, through Valkey: whoever listens hears them, and nothing is stored."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated, Final

import anyio
import redis.exceptions
import structlog
from fastapi import Depends
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from starlette.requests import HTTPConnection

RETRY_WAITS_SECONDS: Final = (1, 2, 4, 8)
SILENCE_BEFORE_PING_SECONDS: Final = 10
PING_ANSWER_SECONDS: Final = 5

log = structlog.get_logger()


async def publish(valkey_client: Redis, channel: str, text: str) -> None:
    """Raises Valkey's `ConnectionError` or `TimeoutError` if it can't be sent."""
    await valkey_client.publish(_channel_prefix(valkey_client) + channel, text)


class ChannelListener:
    """Hears every channel, with one connection for the whole API process, and passes each message to the watches that
    want it. One connection each would use up the client's 100, and logins would fail."""

    def __init__(self, valkey_client: Redis) -> None:
        self._valkey_client = valkey_client
        self._watches: set[ChannelWatch] = set()
        self._is_subscribed = False
        self._failed_tries = 0
        self._lost_at: float | None = None

    async def run(self) -> None:
        """Until it is cancelled. Whatever goes wrong, it subscribes again, for as long as it takes."""
        while True:
            try:
                await self._listen()
            except Exception as error:
                self._lose_watches()
                # Only the first failure, or a long outage would fill the log.
                if self._lost_at is None:
                    self._lost_at = anyio.current_time()
                    log.warning("channels_lost", exc_info=error)

            wait_seconds = RETRY_WAITS_SECONDS[min(self._failed_tries, len(RETRY_WAITS_SECONDS) - 1)]
            self._failed_tries += 1
            await anyio.sleep(wait_seconds)

    @contextmanager
    def watch(self) -> Generator[ChannelWatch]:
        """Forgotten when the `with` block ends. Raises Valkey's `ConnectionError` while not subscribed, since messages
        would be missed."""
        if not self._is_subscribed:
            raise _connection_lost()

        channel_watch = ChannelWatch()
        self._watches.add(channel_watch)
        try:
            yield channel_watch
        finally:
            self._watches.discard(channel_watch)

    async def _listen(self) -> None:
        """Ends only by raising."""
        channel_prefix = _channel_prefix(self._valkey_client)
        async with self._valkey_client.pubsub() as subscription:
            await subscription.psubscribe(f"{channel_prefix}*")
            while True:
                message = await _next_message(subscription)
                if message["type"] == "psubscribe":
                    self._start_watching()
                elif message["type"] == "pmessage":
                    self._pass_on(message["channel"].removeprefix(channel_prefix), message["data"])

    def _start_watching(self) -> None:
        if self._lost_at is not None:
            log.info("channels_found_again", lost_seconds=round(anyio.current_time() - self._lost_at))
            self._lost_at = None
        self._failed_tries = 0
        self._is_subscribed = True

    def _pass_on(self, channel: str, text: str) -> None:
        for channel_watch in self._watches:
            channel_watch.receive(channel, text)

    def _lose_watches(self) -> None:
        self._is_subscribed = False
        for channel_watch in self._watches:
            channel_watch.lose()


class ChannelWatch:
    """What one browser wants to hear. It keeps only the newest message of each channel, so a slow browser skips old
    prices instead of falling behind."""

    def __init__(self) -> None:
        self._channels: frozenset[str] = frozenset()
        self._newest_messages: dict[str, str] = {}
        self._has_news = anyio.Event()
        self._is_lost = False

    def set_channels(self, channels: frozenset[str]) -> None:
        self._channels = channels
        self._newest_messages = {channel: text for channel, text in self._newest_messages.items() if channel in channels}
        # Whoever waits looks again at what it wants to hear.
        self._has_news.set()

    async def next_messages(self, *, max_wait_seconds: float) -> dict[str, str]:
        """By channel. Empty if nothing came in time, or the channels changed. Raises Valkey's `ConnectionError` once the connection is lost."""
        with anyio.move_on_after(max_wait_seconds):
            await self._has_news.wait()
        if self._is_lost:
            raise _connection_lost()

        newest_messages = self._newest_messages
        self._newest_messages = {}
        self._has_news = anyio.Event()
        return newest_messages

    def receive(self, channel: str, text: str) -> None:
        if channel in self._channels:
            self._newest_messages[channel] = text
            self._has_news.set()

    def lose(self) -> None:
        self._is_lost = True
        self._has_news.set()


async def get_channel_listener(connection: HTTPConnection) -> ChannelListener:
    """The app's one listener, started with the server (see `main.py`)."""
    return connection.app.state.channel_listener


AppChannelListener = Annotated[ChannelListener, Depends(get_channel_listener)]


async def _next_message(subscription: PubSub) -> dict[str, str]:
    """Raises Valkey's `TimeoutError` if the connection is open but no longer answers."""
    message = await subscription.get_message(timeout=SILENCE_BEFORE_PING_SECONDS)
    if message is not None:
        return message

    await subscription.ping()
    answer = await subscription.get_message(timeout=PING_ANSWER_SECONDS)
    if answer is None:
        text = "The subscription no longer answers"
        raise redis.exceptions.TimeoutError(text)
    return answer


def _channel_prefix(valkey_client: Redis) -> str:
    """`db4:`. Channels ignore the database number, so without it every folder on this machine would hear the others."""
    return f"db{valkey_client.get_connection_kwargs().get('db', 0)}:"


def _connection_lost() -> redis.exceptions.ConnectionError:
    return redis.exceptions.ConnectionError("Not subscribed to Valkey's channels")
