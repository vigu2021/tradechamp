"""The `candles` table: the price in every finished minute."""

from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.time import UtcDateTime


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
