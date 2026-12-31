"""Every table model, imported in one place. Use this module's `Base`, so Alembic sees all tables."""

from app.candles.models import Candle
from app.core.db import Base
from app.instruments.models import Instrument
from app.users.models import User

__all__ = ["Base", "Candle", "Instrument", "User"]
