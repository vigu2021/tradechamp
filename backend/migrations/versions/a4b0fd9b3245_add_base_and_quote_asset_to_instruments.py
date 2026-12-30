"""add base and quote asset to instruments

Revision ID: a4b0fd9b3245
Revises: 849adbd915ec
Create Date: 2026-12-30 18:54:47.670552
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4b0fd9b3245"
down_revision: str | Sequence[str] | None = "849adbd915ec"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("instruments", sa.Column("base_asset", sa.Text(), nullable=True))
    op.add_column("instruments", sa.Column("quote_asset", sa.Text(), nullable=True))

    # A symbol doesn't say where to cut it. For one ending in USDT it is certain: checked against Binance's whole list.
    # Any other symbol stays empty, so the next step refuses it instead of guessing.
    op.execute("UPDATE instruments SET base_asset = left(symbol, -length('USDT')), quote_asset = 'USDT' WHERE symbol LIKE '_%USDT'")

    op.alter_column("instruments", "base_asset", nullable=False)
    op.alter_column("instruments", "quote_asset", nullable=False)


def downgrade() -> None:
    op.drop_column("instruments", "quote_asset")
    op.drop_column("instruments", "base_asset")
