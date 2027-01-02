from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Final, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer

from app.candles.types import MAX_CANDLES_PER_READ, Timeframe
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.instruments.models import Market

# Python's dates end in the year 9999, and a time near either end can't be moved to UTC or counted back from.
LATEST_UNTIL: Final = datetime(2100, 1, 1, tzinfo=UTC)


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
    is_trading: bool
    oldest_open_time: UtcDateTime | None
    newest_open_time: UtcDateTime | None
    last_price: PlainDecimal | None
    price_24h_ago: PlainDecimal | None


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


class CoinListUpdatedMessage(BaseModel):
    """The whole list, as `GET /chart/instruments` answers it."""

    model_config = ConfigDict(from_attributes=True)

    type: Literal["coin_list_updated"] = "coin_list_updated"
    instruments: list[InstrumentResponse]


class StillConnectedMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["still_connected"] = "still_connected"


class PriceUpdatedMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["price_updated"] = "price_updated"
    instrument_id: int
    candles: list[CandleResponse]


class PriceFeedStoppedMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: Literal["price_feed_stopped"] = "price_feed_stopped"
    instrument_id: int


class FollowPriceMessage(BaseModel):
    """The only thing a browser sends. None for no prices."""

    type: Literal["follow_price"]
    instrument_id: int | None
