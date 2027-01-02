from collections.abc import Sequence
from dataclasses import dataclass

from app.instruments.types import InstrumentSummary


@dataclass(frozen=True)
class CoinListUpdated:
    instruments: Sequence[InstrumentSummary]


@dataclass(frozen=True)
class StillConnected:
    """Only proves that the connection works: nothing else was sent for a while."""


type LiveEvent = CoinListUpdated | StillConnected
