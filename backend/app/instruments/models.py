"""The `instruments` table: what we follow."""

from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Identity, Text, UniqueConstraint, false, func, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.time import UtcDateTime


class Market(StrEnum):
    PERP = "perp"


class LoadProblem(StrEnum):
    NOT_TRADING = "not_trading"
    FAILED = "failed"


class Instrument(Base):
    """One thing you can trade, such as the BTCUSDT perpetual. Never deleted, only made inactive, so its candles stay."""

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
    is_ready: Mapped[bool] = mapped_column(server_default=false())
    load_problem: Mapped[LoadProblem | None]
    created_at: Mapped[UtcDateTime] = mapped_column(DateTime(timezone=True), server_default=func.now())
