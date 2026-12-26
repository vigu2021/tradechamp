import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import Instrument, Market
from app.market_data.service import find_or_create_instrument


@pytest.fixture
async def instrument(database_session: AsyncSession) -> Instrument:
    return await find_or_create_instrument(database_session, symbol="BTCUSDT", market=Market.SPOT)
