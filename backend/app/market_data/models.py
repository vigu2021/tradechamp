"""The `instruments` and `candles` tables: what we follow, and its price in every finished minute."""

from decimal import Decimal
from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Numeric, Text, UniqueConstraint, false, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.time import UtcDateTime


class Market(StrEnum):
    SPOT = "spot"
    PERP = "perp"


class LoadProblem(StrEnum):
    NOT_TRADING = "not_trading"
    FAILED = "failed"


class Instrument(Base):
    """One thing you can trade, such as BTCUSDT on spot. Never deleted, only made inactive, so its candles stay."""

    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("symbol", "market"),
        CheckConstraint("symbol = upper(btrim(symbol)) AND symbol <> ''", name="symbol_normalized"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    symbol: Mapped[str] = mapped_column(Text)
    base_asset: Mapped[str] = mapped_column(Text)
    quote_asset: Mapped[str] = mapped_column(Text)
    market: Mapped[Market]
    is_active: Mapped[bool] = mapped_column(server_default=true())
    # It has caught up since it was added. That doesn't mean its newest candle is recent.
    is_ready: Mapped[bool] = mapped_column(server_default=false())
    # What went wrong with this instrument, until an update works again. Binance not answering at all isn't noted here.
    load_problem: Mapped[LoadProblem | None]
    created_at: Mapped[UtcDateTime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Candle(Base):
    """One finished minute. Larger timeframes are built from these when read, so they can never disagree.

    Postgres sorts `NaN` above `Infinity`, so `< 'Infinity'` refuses both.
    """

    __tablename__ = "candles"
    __table_args__ = (
        CheckConstraint("open_time = date_bin('1 minute', open_time, 'epoch'::timestamptz)", name="whole_minute"),
        CheckConstraint(
            "low > 0 AND low <= least(open, close) AND high >= greatest(open, close) AND high < 'Infinity'", name="price_range"
        ),
        CheckConstraint("volume >= 0 AND volume < 'Infinity'", name="volume_range"),
    )

    instrument_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("instruments.id"), primary_key=True)
    open_time: Mapped[UtcDateTime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[Decimal] = mapped_column(Numeric)
    high: Mapped[Decimal] = mapped_column(Numeric)
    low: Mapped[Decimal] = mapped_column(Numeric)
    close: Mapped[Decimal] = mapped_column(Numeric)
    volume: Mapped[Decimal] = mapped_column(Numeric)
