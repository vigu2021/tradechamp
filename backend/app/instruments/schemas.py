from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from app.core.time import UtcDateTime
from app.instruments.models import Market
from app.instruments.types import WatchStatus

# Binance's longest is about 20.
MAX_SYMBOL_LENGTH: Final = 50


class WatchedInstrumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class TradingPairResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    symbol: str
    base_asset: str
    quote_asset: str
    market: Market


class AddToWatchlistRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=MAX_SYMBOL_LENGTH)
    market: Market
