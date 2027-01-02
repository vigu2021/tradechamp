"""What the chart page reads: the instruments that are ready, their candles, and everything that changes while it is open."""

from collections.abc import Awaitable, Callable
from typing import Annotated, Final

import anyio
import structlog
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ValidationError

from app.auth.dependencies import LoginCheck, SessionLoginCheck, get_current_user
from app.auth.errors import AuthError
from app.chart import service
from app.chart.schemas import (
    CandleResponse,
    CandlesRequest,
    CoinListUpdatedMessage,
    FollowPriceMessage,
    InstrumentResponse,
    PriceFeedStoppedMessage,
    PriceUpdatedMessage,
    StillConnectedMessage,
)
from app.chart.service import LiveChart
from app.chart.types import CoinListUpdated, LiveEvent, PriceFeedStopped, PriceUpdated, StillConnected
from app.core.channel_listener import AppChannelListener
from app.core.db import DatabaseSession, DatabaseSessionFactory, is_postgres_unavailable
from app.core.errors.codes import CoreError
from app.core.errors.response import documented_errors
from app.core.time import to_utc
from app.core.valkey import is_valkey_unavailable
from app.instruments.dependencies import InstrumentId
from app.instruments.errors import InstrumentError
from app.instruments.service import list_ready_instruments
from app.instruments.types import InstrumentSummary

LOGIN_CHECK_SECONDS: Final = 60
LOGIN_ENDED_CLOSE_CODE: Final = 4401

log = structlog.get_logger()

router = APIRouter(
    prefix="/chart",
    tags=["chart"],
    dependencies=[Depends(get_current_user)],
    responses=documented_errors(AuthError.NOT_AUTHENTICATED, CoreError.SERVICE_UNAVAILABLE),
)


@router.get("/instruments")
async def list_instruments(database_session: DatabaseSession) -> list[InstrumentResponse]:
    """The instruments that have caught up, in the order they were added."""
    instruments = await list_ready_instruments(database_session)
    return [InstrumentResponse.model_validate(instrument) for instrument in instruments]


@router.get(
    "/instruments/{instrument_id}/candles", responses=documented_errors(CoreError.VALIDATION_ERROR, InstrumentError.INSTRUMENT_NOT_FOUND)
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


@router.websocket("/live")
async def send_live_chart(
    websocket: WebSocket,
    login_check: SessionLoginCheck,
    channel_listener: AppChannelListener,
    database_session_factory: DatabaseSessionFactory,
) -> None:
    """Everything that changes while a chart page is open. It stays open until the browser leaves, the login ends or a
    store is lost.

    Until it is accepted, a refusal is a normal error response. The browser can't read that, so it asks for the
    instruments to find out why.
    """

    async def read_coin_list() -> list[InstrumentSummary]:
        # A session of its own, or the page would hold a connection for as long as it is open.
        async with database_session_factory() as database_session:
            return await list_ready_instruments(database_session)

    with channel_listener.watch() as channel_watch:
        live_chart = LiveChart(channel_watch, read_coin_list)
        await websocket.accept()
        close_code = await _run_until_one_ends(
            lambda: _listen_to_browser(websocket, live_chart),
            lambda: _send_events(websocket, live_chart),
            lambda: _check_login(login_check, live_chart),
        )

    if close_code is not None:
        await websocket.close(close_code)


async def _run_until_one_ends(*loops: Callable[[], Awaitable[int | None]]) -> int | None:
    """Stops the others, and returns the code to close with: None if the browser left."""
    close_codes: list[int | None] = []

    async def run(loop: Callable[[], Awaitable[int | None]]) -> None:
        close_codes.append(await _run_loop(loop))
        task_group.cancel_scope.cancel()

    async with anyio.create_task_group() as task_group:
        for loop in loops:
            task_group.start_soon(run, loop)
    return close_codes[0]


async def _run_loop(loop: Callable[[], Awaitable[int | None]]) -> int | None:
    try:
        return await loop()
    except WebSocketDisconnect:
        return None
    except Exception as error:
        # An open websocket can't get the normal 503.
        if is_postgres_unavailable(error) or is_valkey_unavailable(error):
            log.warning("live_chart_closed", exception_type=type(error).__name__)
            return status.WS_1013_TRY_AGAIN_LATER
        raise


async def _listen_to_browser(websocket: WebSocket, live_chart: LiveChart) -> int | None:
    """Also how we notice that it left."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return None

        try:
            follow_request = FollowPriceMessage.model_validate_json(message.get("text") or "")
        except ValidationError:
            return status.WS_1008_POLICY_VIOLATION
        live_chart.follow_price(follow_request.instrument_id)


async def _send_events(websocket: WebSocket, live_chart: LiveChart) -> None:
    while True:
        event = await live_chart.next_event()
        await websocket.send_text(_message_for(event).model_dump_json())


async def _check_login(login_check: LoginCheck, live_chart: LiveChart) -> int:
    """Runs on its own, so neither many prices nor a slow browser delay it."""
    while True:
        await anyio.sleep(LOGIN_CHECK_SECONDS)
        if not await login_check.is_still_logged_in():
            return LOGIN_ENDED_CLOSE_CODE
        live_chart.send_coin_list_again()


def _message_for(event: LiveEvent) -> BaseModel:
    match event:
        case CoinListUpdated():
            return CoinListUpdatedMessage.model_validate(event)
        case PriceUpdated():
            return PriceUpdatedMessage.model_validate(event)
        case PriceFeedStopped():
            return PriceFeedStoppedMessage.model_validate(event)
        case StillConnected():
            return StillConnectedMessage()
