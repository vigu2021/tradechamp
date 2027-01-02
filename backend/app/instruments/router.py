"""How an admin manages the watchlist."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, status

from app.auth.dependencies import require_admin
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
    prefix="/watchlist",
    tags=["watchlist"],
    dependencies=[Depends(require_admin)],
    # A route that lists its own 403 or 503 would replace the one here.
    responses=documented_errors(
        AuthError.NOT_AUTHENTICATED,
        AuthError.FORBIDDEN,
        CoreError.ORIGIN_NOT_ALLOWED,
        CoreError.SERVICE_UNAVAILABLE,
        InstrumentError.EXCHANGE_UNAVAILABLE,
    ),
)


@router.get("")
async def list_watchlist(database_session: DatabaseSession, valkey_client: ValkeyClient) -> list[WatchedInstrumentResponse]:
    """The instruments we follow, in the order they were first added, and how their updates are going."""
    watched_instruments = await service.list_watchlist(database_session, valkey_client, now=to_utc(datetime.now(UTC)))
    return [WatchedInstrumentResponse.model_validate(instrument) for instrument in watched_instruments]


@router.get("/available")
async def list_available_pairs(binance_clients: BinanceClientsForRequest) -> list[TradingPairResponse]:
    """Every USDT pair and perpetual that trades on Binance now, so can be added."""
    trading_pairs = await service.list_available_pairs(binance_clients)
    return [TradingPairResponse.model_validate(trading_pair) for trading_pair in trading_pairs]


@router.post(
    "", status_code=status.HTTP_204_NO_CONTENT, responses=documented_errors(InstrumentError.SYMBOL_NOT_TRADING, CoreError.VALIDATION_ERROR)
)
async def add_to_watchlist(
    add_request: AddToWatchlistRequest,
    database_session: DatabaseSession,
    valkey_client: ValkeyClient,
    binance_clients: BinanceClientsForRequest,
) -> None:
    """Follow an instrument. The worker starts loading its candles within a minute. Succeeds if we already follow it."""
    await service.add_to_watchlist(database_session, valkey_client, binance_clients, symbol=add_request.symbol, market=add_request.market)


@router.delete("/{instrument_id}", status_code=status.HTTP_204_NO_CONTENT, responses=documented_errors(CoreError.VALIDATION_ERROR))
async def remove_from_watchlist(instrument_id: InstrumentId, database_session: DatabaseSession, valkey_client: ValkeyClient) -> None:
    """Stop following an instrument. Its candles stay. Succeeds if it is already gone."""
    await service.remove_from_watchlist(database_session, valkey_client, instrument_id)
