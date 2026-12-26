"""The `users` table: who can log in, and with which role."""

from enum import StrEnum

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Identity, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.time import UtcDateTime


class Role(StrEnum):
    ADMIN = "admin"
    VIEWER = "viewer"


class User(Base):
    """An account. Emails are stored trimmed and lowercased: `users/service.py` normalizes them, and a check
    constraint refuses any row written without it."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(btrim(email))", name="email_normalized"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[Role]
    created_at: Mapped[UtcDateTime] = mapped_column(DateTime(timezone=True), server_default=func.now())
