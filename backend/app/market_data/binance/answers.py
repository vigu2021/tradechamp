"""What Binance's answers look like. Pydantic refuses one in another format.

It ignores fields we don't name, except in a candle: that is a list, and has to have exactly these fields.
"""

from typing import Annotated, NamedTuple

from pydantic import BaseModel, Field, RootModel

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
    # Only futures have one.
    contract_type: str | None = Field(alias="contractType", default=None)


class SymbolList(BaseModel):
    symbols: list[ListedSymbol]

    @property
    def by_name(self) -> dict[str, ListedSymbol]:
        return {listed_symbol.symbol: listed_symbol for listed_symbol in self.symbols}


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
