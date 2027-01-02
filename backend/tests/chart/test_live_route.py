import json
from types import TracebackType
from typing import Any, Final, override

import anyio
import httpx2
import pytest
from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker
from starlette.types import ASGIApp

from app.core.channel_listener import ChannelListener
from app.core.db import create_database_session_factory, open_database_engine
from app.instruments.coin_news import publish_coins_changed
from app.instruments.models import Instrument
from app.main import wrap_with_tracing
from tests.support.channels import cut_subscriptions, wait_until_subscribed
from tests.support.helpers import FAKE_SESSION_TOKEN, ORIGIN_HEADERS, UNREACHABLE_DATABASE_URL, assert_error
from tests.support.websocket_client import WebsocketClosedError, WebsocketConnection, open_websocket

pytestmark = pytest.mark.anyio

LIVE_PATH: Final = "/chart/live"
A_MOMENT: Final = 0.02


@pytest.fixture(autouse=True)
def short_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.chart.service.COIN_LIST_DELAY_SECONDS", A_MOMENT)


@pytest.fixture
async def app(api: FastAPI, client: httpx2.AsyncClient) -> ASGIApp:
    """The app behind `client`, once it hears Valkey's channels."""
    del client
    await wait_until_subscribed(api.state.channel_listener)
    return wrap_with_tracing(api)


@pytest.mark.parametrize("cookies", [{}, {"tradechamp_session": FAKE_SESSION_TOKEN}], ids=["no cookie", "made-up cookie"])
async def test_it_needs_a_login(app: ASGIApp, cookies: dict[str, str]) -> None:
    async with open_websocket(app, LIVE_PATH, cookies=cookies) as connection:
        assert connection.refusal is not None
        assert_error(connection.refusal, 401, "not_authenticated")


async def test_it_is_refused_while_the_api_does_not_hear_valkey(
    app: ASGIApp, api: FastAPI, logged_in_client: httpx2.AsyncClient, valkey_client: Redis
) -> None:
    api.state.channel_listener = ChannelListener(valkey_client)

    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        assert connection.refusal is not None
        assert_error(connection.refusal, 503, "service_unavailable")


async def test_it_sends_the_same_list_as_the_normal_request(
    app: ASGIApp, logged_in_client: httpx2.AsyncClient, instrument: Instrument
) -> None:
    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        message = await _receive(connection)

    listed_instruments = (await logged_in_client.get("/chart/instruments")).json()
    assert [listed["id"] for listed in listed_instruments] == [instrument.id]
    assert message == {"type": "coin_list_updated", "instruments": listed_instruments}


async def test_a_change_sends_a_new_list(
    app: ASGIApp, logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument, valkey_client: Redis
) -> None:
    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        assert len((await _receive(connection))["instruments"]) == 1
        instrument.is_active = False
        await database_session.commit()

        await publish_coins_changed(valkey_client)

        assert await _receive(connection) == {"type": "coin_list_updated", "instruments": []}


async def test_it_says_when_nothing_is_new(app: ASGIApp, logged_in_client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.chart.service.MAX_SILENCE_SECONDS", A_MOMENT)

    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        await _receive(connection)

        assert await _receive(connection) == {"type": "still_connected"}


async def test_the_list_comes_again_with_every_login_check(
    app: ASGIApp, logged_in_client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even if the news about a change was lost."""
    monkeypatch.setattr("app.chart.router.LOGIN_CHECK_SECONDS", A_MOMENT)

    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        await _receive(connection)

        assert (await _receive(connection))["type"] == "coin_list_updated"


async def test_it_closes_once_the_login_ended(app: ASGIApp, logged_in_client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.chart.router.LOGIN_CHECK_SECONDS", A_MOMENT)

    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        await _receive(connection)
        await logged_in_client.post("/auth/logout", headers=ORIGIN_HEADERS)

        assert await _close_code(connection) == 4401


async def test_an_outage_is_not_a_logout(
    app: ASGIApp, api: FastAPI, logged_in_client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.chart.router.LOGIN_CHECK_SECONDS", A_MOMENT)
    async with open_database_engine(UNREACHABLE_DATABASE_URL) as unreachable_engine:
        sessions = iter([api.state.database_session_factory] * 2)
        unreachable_session_factory = create_database_session_factory(unreachable_engine)

        # The login when it opens and the first list work, and the next look at the login fails.
        def open_session() -> AsyncSession:
            return next(sessions, unreachable_session_factory)()

        api.state.database_session_factory = open_session

        async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
            assert await _close_code(connection) == 1013


@pytest.mark.parametrize("sent", ["hello", b"hello"], ids=["text", "bytes"])
async def test_a_message_it_does_not_know_closes_it(app: ASGIApp, logged_in_client: httpx2.AsyncClient, sent: str | bytes) -> None:
    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        if isinstance(sent, str):
            await connection.send_text(sent)
        else:
            await connection.send_bytes(sent)

        assert await _close_code(connection) == 1008


async def test_it_closes_when_valkey_is_lost(app: ASGIApp, logged_in_client: httpx2.AsyncClient, valkey_client: Redis) -> None:
    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        await _receive(connection)

        await cut_subscriptions(valkey_client)

        assert await _close_code(connection) == 1013


async def test_it_holds_no_database_session_while_it_is_open(
    app: ASGIApp, api: FastAPI, logged_in_client: httpx2.AsyncClient, database_connection: AsyncConnection
) -> None:
    open_sessions: set[AsyncSession] = set()

    class NoticedSession(AsyncSession):
        @override
        async def __aenter__(self) -> AsyncSession:
            open_sessions.add(self)
            return await super().__aenter__()

        @override
        async def __aexit__(self, type_: type[BaseException] | None, value: BaseException | None, traceback: TracebackType | None) -> None:
            await super().__aexit__(type_, value, traceback)
            open_sessions.remove(self)

    api.state.database_session_factory = async_sessionmaker(
        bind=database_connection, class_=NoticedSession, join_transaction_mode="create_savepoint", expire_on_commit=False
    )

    async with open_websocket(app, LIVE_PATH, cookies=dict(logged_in_client.cookies)) as connection:
        await _receive(connection)

        assert open_sessions == set()


async def _receive(connection: WebsocketConnection) -> dict[str, Any]:
    return json.loads(await connection.receive_text())


async def _close_code(connection: WebsocketConnection) -> int:
    """Reads what was sent before it."""
    with anyio.fail_after(5):
        while True:
            try:
                await connection.receive_text()
            except WebsocketClosedError as closed:
                return closed.code
