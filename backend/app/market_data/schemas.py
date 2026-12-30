from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Final

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer

from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data.models import Market
from app.market_data.types import MAX_CANDLES_PER_READ, Timeframe, WatchStatus

# Python's dates end in the year 9999, and a time near either end can't be moved to UTC or counted back from.
LATEST_UNTIL: Final = datetime(2100, 1, 1, tzinfo=UTC)
# Binance's longest is about 20.
MAX_SYMBOL_LENGTH: Final = 50


def _plain_text(value: Decimal) -> str:
    """Decimal("6.3E-7") becomes "0.00000063", and Decimal("49249.96000000") becomes "49249.96"."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


PlainDecimal = Annotated[Decimal, PlainSerializer(_plain_text, return_type=str)]


class InstrumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    base_asset: str
    quote_asset: str
    market: Market
    oldest_open_time: UtcDateTime | None
    newest_open_time: UtcDateTime | None
    last_price: PlainDecimal | None
    price_24h_ago: PlainDecimal | None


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


class CandlesRequest(BaseModel):
    timeframe: Timeframe
    until: AwareDatetime = Field(ge=UNIX_EPOCH, le=LATEST_UNTIL)
    count: int = Field(ge=1, le=MAX_CANDLES_PER_READ)


class CandleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    open_time: UtcDateTime
    open: PlainDecimal
    high: PlainDecimal
    low: PlainDecimal
    close: PlainDecimal
    volume: PlainDecimal
