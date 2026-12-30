from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.crud import insert_or_reactivate_instrument_unless_active
from app.market_data.models import Instrument, Market


async def add_usdt_instrument(database_session: AsyncSession, base_asset: str, market: Market, *, is_ready: bool = True) -> Instrument:
    """Commits, so other sessions see it. An instrument that isn't ready is what the watchlist adds."""
    instrument_id = await insert_or_reactivate_instrument_unless_active(
        database_session, symbol=f"{base_asset}USDT", base_asset=base_asset, quote_asset="USDT", market=market
    )
    instrument = await database_session.get_one(Instrument, instrument_id)
    instrument.is_ready = is_ready
    await database_session.commit()
    return instrument
