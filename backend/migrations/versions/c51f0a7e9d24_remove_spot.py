"""remove spot

Deletes every spot instrument with its candles, for good: a downgrade allows spot again, but can't bring them back.

Revision ID: c51f0a7e9d24
Revises: eb7fd58d4892
Create Date: 2026-12-31 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c51f0a7e9d24"
down_revision: str | Sequence[str] | None = "eb7fd58d4892"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM candles USING instruments WHERE candles.instrument_id = instruments.id AND instruments.market = 'spot'")
    op.execute("DELETE FROM instruments WHERE market = 'spot'")
    op.drop_constraint(op.f("instruments_market_check"), "instruments", type_="check")
    op.create_check_constraint(op.f("instruments_market_check"), "instruments", "market IN ('perp')")


def downgrade() -> None:
    op.drop_constraint(op.f("instruments_market_check"), "instruments", type_="check")
    op.create_check_constraint(op.f("instruments_market_check"), "instruments", "market IN ('spot', 'perp')")
