"""add users

Revision ID: 8d0362da7e8a
Revises: 2efd73e2e840
Create Date: 2026-12-19 16:19:37.134986
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8d0362da7e8a"
down_revision: str | Sequence[str] | None = "2efd73e2e840"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("users_pkey")),
        sa.UniqueConstraint("email", name=op.f("users_email_key")),
        sa.CheckConstraint("role IN ('admin', 'viewer')", name=op.f("users_role_check")),
    )


def downgrade() -> None:
    op.drop_table("users")
