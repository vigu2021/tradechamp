"""How an admin manages the watchlist."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status

from app.auth.dependencies import AdminUser, get_current_user
from app.auth.errors import AuthError
from app.core.db import DatabaseSession
from app.core.errors.codes import CoreError
from app.core.errors.response import documented_errors
from app.core.time import to_utc
from app.core.valkey import ValkeyClient
from app.instruments import service
from app.instruments.dependencies import BinanceClientsForRequest, InstrumentId
from app.instruments.errors import InstrumentError
from app.instruments.schemas import AddToWatchlistRequest, TradingPairResponse, WatchedInstrumentResponse

router = APIRouter(
    prefix="/market-data",
    tags=["market-data"],
    dependencies=[Depends(get_current_user)],
    responses=documented_errors(AuthError.NOT_AUTHENTICATED, CoreError.SERVICE_UNAVAILABLE),
)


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
    responses=documented_errors(AuthError.FORBIDDEN, CoreError.SERVICE_UNAVAILABLE, InstrumentError.EXCHANGE_UNAVAILABLE),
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
        InstrumentError.SYMBOL_NOT_TRADING,
        CoreError.VALIDATION_ERROR,
        CoreError.SERVICE_UNAVAILABLE,
        InstrumentError.EXCHANGE_UNAVAILABLE,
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
