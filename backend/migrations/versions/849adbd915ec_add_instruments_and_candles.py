"""add instruments and candles

Revision ID: 849adbd915ec
Revises: 44222be288f1
Create Date: 2026-12-26 14:21:00.903792
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "849adbd915ec"
down_revision: str | Sequence[str] | None = "44222be288f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "instruments",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("market", sa.Enum("spot", "perp", name="market", native_enum=False, create_constraint=True, length=None), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("symbol = upper(btrim(symbol)) AND symbol <> ''", name=op.f("instruments_symbol_normalized_check")),
        sa.PrimaryKeyConstraint("id", name=op.f("instruments_pkey")),
        sa.UniqueConstraint("symbol", "market", name=op.f("instruments_symbol_market_key")),
    )
    op.create_table(
        "candles",
        sa.Column("instrument_id", sa.BigInteger(), nullable=False),
        sa.Column("open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Numeric(), nullable=False),
        sa.Column("high", sa.Numeric(), nullable=False),
        sa.Column("low", sa.Numeric(), nullable=False),
        sa.Column("close", sa.Numeric(), nullable=False),
        sa.Column("volume", sa.Numeric(), nullable=False),
        sa.CheckConstraint("open_time = date_bin('1 minute', open_time, 'epoch'::timestamptz)", name=op.f("candles_whole_minute_check")),
        sa.CheckConstraint(
            "low > 0 AND low <= least(open, close) AND high >= greatest(open, close) AND high < 'Infinity'",
            name=op.f("candles_price_range_check"),
        ),
        sa.CheckConstraint("volume >= 0 AND volume < 'Infinity'", name=op.f("candles_volume_range_check")),
        sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("candles_instrument_id_fkey")),
        sa.PrimaryKeyConstraint("instrument_id", "open_time", name=op.f("candles_pkey")),
    )


def downgrade() -> None:
    op.drop_table("candles")
    op.drop_table("instruments")
