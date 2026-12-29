"""What the chart page reads: the instruments we follow, and their candles."""

from typing import Annotated, Final

from fastapi import APIRouter, Path, Query

from app.auth.dependencies import CurrentUser
from app.auth.errors import AuthError
from app.core.db import DatabaseSession
from app.core.errors.codes import CoreError
from app.core.errors.response import documented_errors
from app.core.time import to_utc
from app.market_data import service
from app.market_data.errors import MarketDataError
from app.market_data.schemas import CandleResponse, CandlesRequest, InstrumentResponse

LARGEST_POSTGRES_BIGINT: Final = 2**63 - 1

router = APIRouter(
    prefix="/market-data", tags=["market-data"], responses=documented_errors(AuthError.NOT_AUTHENTICATED, CoreError.SERVICE_UNAVAILABLE)
)


@router.get("/instruments")
async def list_instruments(_current_user: CurrentUser, database_session: DatabaseSession) -> list[InstrumentResponse]:
    """The active instruments, in the order they were added."""
    instruments = await service.list_active_instruments(database_session)
    return [InstrumentResponse.model_validate(instrument) for instrument in instruments]


@router.get(
    "/instruments/{instrument_id}/candles", responses=documented_errors(CoreError.VALIDATION_ERROR, MarketDataError.INSTRUMENT_NOT_FOUND)
)
async def list_candles(
    _current_user: CurrentUser,
    database_session: DatabaseSession,
    instrument_id: Annotated[int, Path(ge=1, le=LARGEST_POSTGRES_BIGINT)],
    candles_request: Annotated[CandlesRequest, Query()],
) -> list[CandleResponse]:
    """The last `count` candles as they were at `until`, oldest first. Times without any trades are left out."""
    instrument = await service.find_active_instrument(database_session, instrument_id)
    candles = await service.read_candles(
        database_session,
        instrument.id,
        timeframe=candles_request.timeframe,
        until=to_utc(candles_request.until),
        max_count=candles_request.count,
    )

    return [CandleResponse.model_validate(candle) for candle in candles]
