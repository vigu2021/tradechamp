"""Every table model, imported in one place. Use this module's `Base`, so Alembic sees all tables."""

from app.core.db import Base
from app.market_data.models import Candle, Instrument
from app.users.models import User

__all__ = ["Base", "Candle", "Instrument", "User"]
