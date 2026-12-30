from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.core.time import UtcDateTime
from app.market_data.models import LoadProblem, Market

MINUTE_LENGTH: Final = timedelta(minutes=1)
MAX_CANDLES_PER_READ: Final = 1000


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
class TradingPair:
    """What is traded and what it is priced in: BTCUSDT is BTC priced in USDT."""

    symbol: str
    base_asset: str
    quote_asset: str
    market: Market


@dataclass(frozen=True, kw_only=True, slots=True)
class MinuteCandle:
    """A finished 1-minute candle, ready to save. `volume` is in the coin, not in USDT."""

    open_time: UtcDateTime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


@dataclass(frozen=True, kw_only=True, slots=True)
class TimeframeCandle:
    """A candle of any timeframe. It is incomplete while minutes are missing, or its time isn't over yet."""

    open_time: UtcDateTime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    is_complete: bool


@dataclass(frozen=True, kw_only=True, slots=True)
class InstrumentSummary:
    """An instrument with the two ends of its history and its latest price: all None while it has no candles.

    `price_24h_ago` is a day before `newest_open_time`, not before now, and None if the history is shorter.
    """

    id: int
    symbol: str
    base_asset: str
    quote_asset: str
    market: Market
    is_ready: bool
    load_problem: LoadProblem | None
    oldest_open_time: UtcDateTime | None
    newest_open_time: UtcDateTime | None
    last_price: Decimal | None
    price_24h_ago: Decimal | None


class WatchStatus(StrEnum):
    NOT_UPDATING = "not_updating"
    NOT_TRADING = "not_trading"
    FAILED = "failed"
    UP_TO_DATE = "up_to_date"
    BEHIND = "behind"
    WAITING = "waiting"
    LOADING = "loading"


@dataclass(frozen=True, kw_only=True, slots=True)
class WatchedInstrument:
    """An instrument on the watchlist, and how its updates are going.

    `loaded_percent` is how much of the time from its first candle to now has candles. It is 0 without candles, and never
    100, since the newest minutes are always missing. `is_trading` is what the worker last saw at Binance.
    """

    id: int
    symbol: str
    base_asset: str
    quote_asset: str
    market: Market
    is_ready: bool
    is_trading: bool
    oldest_open_time: UtcDateTime | None
    newest_open_time: UtcDateTime | None
    status: WatchStatus
    loaded_percent: int
