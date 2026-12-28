from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer

from app.core.time import UtcDateTime
from app.market_data.models import Market


def _plain_text(value: Decimal) -> str:
    """Decimal("6.3E-7") becomes "0.00000063", and Decimal("49249.96000000") becomes "49249.96"."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


PlainDecimal = Annotated[Decimal, PlainSerializer(_plain_text, return_type=str)]


class InstrumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    market: Market
    oldest_open_time: UtcDateTime | None
    newest_open_time: UtcDateTime | None
    last_price: PlainDecimal | None
    price_24h_ago: PlainDecimal | None


class CandleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    open_time: UtcDateTime
    open: PlainDecimal
    high: PlainDecimal
    low: PlainDecimal
    close: PlainDecimal
    volume: PlainDecimal
