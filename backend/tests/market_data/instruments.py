from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import Instrument, Market
from app.market_data.service import find_or_create_instrument


async def add_usdt_instrument(database_session: AsyncSession, base_asset: str, market: Market) -> Instrument:
    return await find_or_create_instrument(
        database_session, symbol=f"{base_asset}USDT", base_asset=base_asset, quote_asset="USDT", market=market
    )
