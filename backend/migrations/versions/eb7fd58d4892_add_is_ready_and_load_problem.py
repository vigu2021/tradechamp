"""add is_ready and load_problem

Revision ID: eb7fd58d4892
Revises: a4b0fd9b3245
Create Date: 2026-12-30 23:37:49.033657
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "eb7fd58d4892"
down_revision: str | Sequence[str] | None = "a4b0fd9b3245"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("instruments", sa.Column("is_ready", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column(
        "instruments",
        sa.Column(
            "load_problem",
            sa.Enum("not_trading", "failed", name="loadproblem", native_enum=False, create_constraint=True, length=None),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("instruments", "load_problem")
    op.drop_column("instruments", "is_ready")
