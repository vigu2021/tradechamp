"""The `users` table: who can log in, and with which role."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, Identity, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# Named by `CONSTRAINT_NAMING_CONVENTION` (see `core/db.py`).
ROLE_CHECK_CONSTRAINT = "users_role_check"


class Role(StrEnum):
    ADMIN = "admin"
    VIEWER = "viewer"


class User(Base):
    """An account. Emails are stored trimmed and lowercased (see `users/service.py`)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[Role]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
