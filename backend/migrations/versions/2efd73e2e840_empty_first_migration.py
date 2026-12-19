"""empty first migration

Revision ID: 2efd73e2e840
Revises:
Create Date: 2026-12-19 14:57:31.342302
"""

from collections.abc import Sequence

revision: str = "2efd73e2e840"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
