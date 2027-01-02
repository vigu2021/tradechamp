from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from app.candles.types import MINUTE_LENGTH
from app.core.time import UtcDateTime, to_utc
from app.instruments.live_minutes import RecentMinutes, read_message
from app.instruments.types import LiveMinute

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))


def test_of_two_versions_the_one_with_more_trades_stays() -> None:
    """Whichever came first: the answer to our request can be older than what the websocket sent meanwhile."""
    recent_minutes = RecentMinutes()

    recent_minutes.add([_minute(MIDNIGHT, trade_count=5), _minute(MIDNIGHT, trade_count=9), _minute(MIDNIGHT, trade_count=7)])

    assert read_message(recent_minutes.to_message()) == [_minute(MIDNIGHT, trade_count=9)]


def test_only_the_newest_fifteen_stay_oldest_first() -> None:
    recent_minutes = RecentMinutes()
    minutes = [_minute(MIDNIGHT + number * MINUTE_LENGTH, trade_count=1) for number in range(17)]

    recent_minutes.add(minutes[10:])
    recent_minutes.add(minutes[:10])

    assert read_message(recent_minutes.to_message()) == minutes[2:]


def _minute(open_time: UtcDateTime, *, trade_count: int) -> LiveMinute:
    price = Decimal("27000.10") + trade_count
    return LiveMinute(open_time=open_time, open=price, high=price, low=price, close=price, volume=Decimal("0.001"), trade_count=trade_count)
