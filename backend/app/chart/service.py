from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.service import read_candles
from app.candles.types import Timeframe, TimeframeCandle
from app.core.time import UtcDateTime
from app.instruments.service import read_ready_instrument


async def read_ready_instrument_candles(
    database_session: AsyncSession, instrument_id: int, *, timeframe: Timeframe, until: UtcDateTime, max_count: int
) -> list[TimeframeCandle]:
    """`read_candles` for an instrument the chart may show. Raises `AppError(INSTRUMENT_NOT_FOUND)` for any other."""
    instrument = await read_ready_instrument(database_session, instrument_id)
    return await read_candles(database_session, instrument.id, timeframe=timeframe, until=until, max_count=max_count)
