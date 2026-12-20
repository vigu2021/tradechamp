"""check emails are normalized

Revision ID: 44222be288f1
Revises: 8d0362da7e8a
Create Date: 2026-12-21 01:02:51.890165
"""

from collections.abc import Sequence

from alembic import op

revision: str = "44222be288f1"
down_revision: str | Sequence[str] | None = "8d0362da7e8a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_check_constraint(op.f("users_email_normalized_check"), "users", "email = lower(btrim(email))")


def downgrade() -> None:
    op.drop_constraint(op.f("users_email_normalized_check"), "users", type_="check")
