"""A coin's newest minutes while they still change, and the Valkey message that carries them to the charts."""

from collections.abc import Iterable
from typing import Final

from pydantic import TypeAdapter

from app.core.time import UtcDateTime
from app.instruments.models import Market
from app.instruments.types import LiveMinute

# A chart shows saved candles, and these after them. The worker saves about 2 minutes late, so this leaves it plenty of room.
RECENT_MINUTES: Final = 15

MESSAGE: Final = TypeAdapter(list[LiveMinute])


class RecentMinutes:
    """One coin's newest minutes, at most `RECENT_MINUTES`."""

    def __init__(self) -> None:
        self._minutes: dict[UtcDateTime, LiveMinute] = {}

    def add(self, minutes: Iterable[LiveMinute]) -> None:
        """Of two versions of a minute, the one with more trades is newer, whichever came first."""
        for minute in minutes:
            known_minute = self._minutes.get(minute.open_time)
            if known_minute is None or minute.trade_count >= known_minute.trade_count:
                self._minutes[minute.open_time] = minute

        newest_open_times = sorted(self._minutes)[-RECENT_MINUTES:]
        self._minutes = {open_time: self._minutes[open_time] for open_time in newest_open_times}

    def to_message(self) -> str:
        """Oldest first."""
        return MESSAGE.dump_json(list(self._minutes.values())).decode()


def channel_name(market: Market, symbol: str) -> str:
    return f"live_minutes:{market}:{symbol}"


def read_message(text: str) -> list[LiveMinute]:
    return MESSAGE.validate_json(text)
