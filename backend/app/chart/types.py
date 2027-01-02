from collections.abc import Sequence
from dataclasses import dataclass

from app.instruments.types import InstrumentSummary, LiveMinute


@dataclass(frozen=True)
class CoinListUpdated:
    instruments: Sequence[InstrumentSummary]


@dataclass(frozen=True)
class PriceUpdated:
    """The coin's newest minutes, oldest first. The last one is usually still changing."""

    instrument_id: int
    candles: Sequence[LiveMinute]


@dataclass(frozen=True)
class PriceFeedStopped:
    """No prices for a while, or the coin isn't one we have prices of. The next `PriceUpdated` ends it."""

    instrument_id: int


@dataclass(frozen=True)
class StillConnected:
    """Only proves that the connection works: nothing else was sent for a while."""


type LiveEvent = CoinListUpdated | PriceUpdated | PriceFeedStopped | StillConnected
