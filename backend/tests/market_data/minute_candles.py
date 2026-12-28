from decimal import Decimal

from app.core.time import UtcDateTime
from app.market_data.types import MinuteCandle


def minute_candle(open_time: UtcDateTime, *, price: int = 100, close: int | None = None, volume: int = 1) -> MinuteCandle:
    """A minute that opens at `price`, moves 1 up and down, and closes at `close`, or where it opened."""
    return MinuteCandle(
        open_time=open_time,
        open=Decimal(price),
        high=Decimal(price + 1),
        low=Decimal(price - 1),
        close=Decimal(price if close is None else close),
        volume=Decimal(volume),
    )
