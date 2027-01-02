from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from app.core.time import UtcDateTime
from app.instruments.models import LoadProblem, Market

COINS_CHANGED_CHANNEL: Final = "coins_changed"


@dataclass(frozen=True, kw_only=True, slots=True)
class TradingPair:
    """What is traded and what it is priced in: BTCUSDT is BTC priced in USDT."""

    symbol: str
    base_asset: str
    quote_asset: str
    market: Market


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

    @property
    def is_trading(self) -> bool:
        """What the worker last saw at Binance."""
        return self.load_problem is not LoadProblem.NOT_TRADING


@dataclass(frozen=True, kw_only=True, slots=True)
class LiveMinute:
    """A minute that can still change. It isn't a `MinuteCandle`, so ty refuses to save one."""

    open_time: UtcDateTime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    trade_count: int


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
    100, since the newest minutes are always missing.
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
