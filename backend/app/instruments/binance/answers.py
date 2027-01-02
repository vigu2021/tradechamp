"""What Binance's answers look like. Pydantic refuses one in another format.

It ignores fields we don't name, except in a candle: that is a list, and has to have exactly these fields.
"""

from typing import Annotated, Final, Literal, NamedTuple

from pydantic import BaseModel, Field, RootModel, TypeAdapter

# Binance sends prices as text. A number would already have lost decimals, so it is refused.
# A negative one passes, so that Postgres refuses it and names the candle.
type DecimalText = Annotated[str, Field(pattern=r"^-?\d+(\.\d+)?$")]


class Refusal(BaseModel):
    code: int


class Clock(BaseModel):
    server_time_milliseconds: int = Field(alias="serverTime")


class ListedSymbol(BaseModel):
    symbol: str
    base_asset: str = Field(alias="baseAsset")
    quote_asset: str = Field(alias="quoteAsset")
    status: str
    contract_type: str = Field(alias="contractType")


class SymbolList(BaseModel):
    symbols: list[ListedSymbol]


class CandleRow(NamedTuple):
    """Binance sends each candle as a list, so the order of these fields matters."""

    open_time_milliseconds: int
    open: DecimalText
    high: DecimalText
    low: DecimalText
    close: DecimalText
    volume: DecimalText
    close_time_milliseconds: int
    quote_volume: str
    trade_count: int
    taker_buy_volume: str
    taker_buy_quote_volume: str
    unused: str


class CandlePage(RootModel[list[CandleRow]]):
    pass


class StreamConfirmation(BaseModel):
    """The websocket's answer to a request of ours. A refusal has an `error` and no `result`, so it doesn't fit."""

    id: int
    result: None


class MinuteInStream(BaseModel):
    open_time_milliseconds: int = Field(alias="t")
    interval: Literal["1m"] = Field(alias="i")
    open: DecimalText = Field(alias="o")
    high: DecimalText = Field(alias="h")
    low: DecimalText = Field(alias="l")
    close: DecimalText = Field(alias="c")
    volume: DecimalText = Field(alias="v")
    trade_count: int = Field(alias="n")


class StreamedCandle(BaseModel):
    symbol: str = Field(alias="s")
    candle: MinuteInStream = Field(alias="k")


StreamMessage: Final = TypeAdapter[StreamConfirmation | StreamedCandle](StreamConfirmation | StreamedCandle)
