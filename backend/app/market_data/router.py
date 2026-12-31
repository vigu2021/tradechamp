"""What the chart page reads, the instruments that are ready and their candles, and how an admin manages the watchlist."""

from datetime import UTC, datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Path, Query, status

from app.auth.dependencies import AdminUser, get_current_user
from app.auth.errors import AuthError
from app.core.db import DatabaseSession
from app.core.errors.codes import CoreError
from app.core.errors.response import documented_errors
from app.core.time import to_utc
from app.core.valkey import ValkeyClient
from app.market_data import service
from app.market_data.dependencies import BinanceClientsForRequest
from app.market_data.errors import MarketDataError
from app.market_data.schemas import (
    AddToWatchlistRequest,
    CandleResponse,
    CandlesRequest,
    InstrumentResponse,
    TradingPairResponse,
    WatchedInstrumentResponse,
)

LARGEST_POSTGRES_BIGINT: Final = 2**63 - 1

InstrumentId = Annotated[int, Path(ge=1, le=LARGEST_POSTGRES_BIGINT)]

router = APIRouter(
    prefix="/market-data",
    tags=["market-data"],
    dependencies=[Depends(get_current_user)],
    responses=documented_errors(AuthError.NOT_AUTHENTICATED, CoreError.SERVICE_UNAVAILABLE),
)


@router.get("/instruments")
async def list_instruments(database_session: DatabaseSession) -> list[InstrumentResponse]:
    """The instruments that have caught up, in the order they were added."""
    instruments = await service.list_ready_instruments(database_session)
    return [InstrumentResponse.model_validate(instrument) for instrument in instruments]


@router.get(
    "/instruments/{instrument_id}/candles", responses=documented_errors(CoreError.VALIDATION_ERROR, MarketDataError.INSTRUMENT_NOT_FOUND)
)
async def list_candles(
    database_session: DatabaseSession, instrument_id: InstrumentId, candles_request: Annotated[CandlesRequest, Query()]
) -> list[CandleResponse]:
    """The last `count` candles as they were at `until`, oldest first. Times without any trades are left out."""
    candles = await service.read_ready_instrument_candles(
        database_session,
        instrument_id,
        timeframe=candles_request.timeframe,
        until=to_utc(candles_request.until),
        max_count=candles_request.count,
    )

    return [CandleResponse.model_validate(candle) for candle in candles]


@router.get("/watchlist", responses=documented_errors(AuthError.FORBIDDEN))
async def list_watchlist(
    _admin_user: AdminUser, database_session: DatabaseSession, valkey_client: ValkeyClient
) -> list[WatchedInstrumentResponse]:
    """The instruments we follow, in the order they were first added, and how their updates are going."""
    watched_instruments = await service.list_watchlist(database_session, valkey_client, now=to_utc(datetime.now(UTC)))
    return [WatchedInstrumentResponse.model_validate(instrument) for instrument in watched_instruments]


# The router's own 503 is listed again, because a route's 503 replaces it.
@router.get(
    "/watchlist/available",
    responses=documented_errors(AuthError.FORBIDDEN, CoreError.SERVICE_UNAVAILABLE, MarketDataError.EXCHANGE_UNAVAILABLE),
)
async def list_available_pairs(_admin_user: AdminUser, binance_clients: BinanceClientsForRequest) -> list[TradingPairResponse]:
    """Every USDT pair and perpetual that trades on Binance now, so can be added."""
    trading_pairs = await service.list_available_pairs(binance_clients)
    return [TradingPairResponse.model_validate(trading_pair) for trading_pair in trading_pairs]


@router.post(
    "/watchlist",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=documented_errors(
        CoreError.ORIGIN_NOT_ALLOWED,
        AuthError.FORBIDDEN,
        MarketDataError.SYMBOL_NOT_TRADING,
        CoreError.VALIDATION_ERROR,
        CoreError.SERVICE_UNAVAILABLE,
        MarketDataError.EXCHANGE_UNAVAILABLE,
    ),
)
async def add_to_watchlist(
    _admin_user: AdminUser,
    add_request: AddToWatchlistRequest,
    database_session: DatabaseSession,
    binance_clients: BinanceClientsForRequest,
    valkey_client: ValkeyClient,
) -> None:
    """Follow an instrument. The worker starts loading its candles at once. Succeeds if we already follow it."""
    await service.add_to_watchlist(database_session, binance_clients, valkey_client, symbol=add_request.symbol, market=add_request.market)


@router.delete(
    "/watchlist/{instrument_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=documented_errors(CoreError.ORIGIN_NOT_ALLOWED, AuthError.FORBIDDEN, CoreError.VALIDATION_ERROR),
)
async def remove_from_watchlist(_admin_user: AdminUser, instrument_id: InstrumentId, database_session: DatabaseSession) -> None:
    """Stop following an instrument. Its candles stay. Succeeds if it is already gone."""
    await service.remove_from_watchlist(database_session, instrument_id)
