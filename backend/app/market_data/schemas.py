from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

MINUTE_LENGTH: Final = timedelta(minutes=1)
UNIX_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)


class Timeframe(StrEnum):
    ONE_MINUTE = "1m"
    FIVE_MINUTES = "5m"
    FIFTEEN_MINUTES = "15m"
    ONE_HOUR = "1h"
    FOUR_HOURS = "4h"
    ONE_DAY = "1d"


TIMEFRAME_LENGTHS: Final[dict[Timeframe, timedelta]] = {
    Timeframe.ONE_MINUTE: MINUTE_LENGTH,
    Timeframe.FIVE_MINUTES: timedelta(minutes=5),
    Timeframe.FIFTEEN_MINUTES: timedelta(minutes=15),
    Timeframe.ONE_HOUR: timedelta(hours=1),
    Timeframe.FOUR_HOURS: timedelta(hours=4),
    Timeframe.ONE_DAY: timedelta(days=1),
}


@dataclass(frozen=True, kw_only=True, slots=True)
class MinuteCandle:
    """A finished 1-minute candle, ready to save. `volume` is in the coin, not in USDT."""

    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, kw_only=True, slots=True)
class TimeframeCandle:
    """A candle of any timeframe. It is incomplete while minutes are missing, or its time isn't over yet."""

    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    is_complete: bool
