from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import hash_password
from app.core.time import to_utc
from app.market_data.binance.client import BinanceClient, create_binance_clients
from app.market_data.dependencies import get_binance_clients
from app.market_data.models import Instrument, Market
from app.users.models import Role
from app.users.service import create_user
from tests.market_data.fake_clock import FakeClock
from tests.market_data.instruments import add_usdt_instrument
from tests.support.fake_binance import FakeBinance, recorded_rows
from tests.support.helpers import FAKE_EMAIL, FAKE_PASSWORD, ORIGIN_HEADERS


@pytest.fixture
async def instrument(database_session: AsyncSession) -> Instrument:
    return await add_usdt_instrument(database_session, "BTC", Market.PERP)


@pytest.fixture(autouse=True)
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """So no test really waits between requests."""
    clock = FakeClock()
    monkeypatch.setattr("app.market_data.binance.client.current_time", clock.current_time)
    monkeypatch.setattr("app.market_data.binance.client.sleep", clock.sleep)
    return clock


@pytest.fixture
def fake_binance() -> FakeBinance:
    """BTCUSDT from 12:20 to 14:19 on 2023-03-24, with Binance's own gap from 12:40 to 13:59: 40 candles. They were recorded
    on spot, whose candles have the same format.

    At 14:21 the last one ended 60 seconds ago.
    """
    return FakeBinance(rows=recorded_rows("btcusdt_spot_around_a_gap.json"), now=to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC)))


@pytest.fixture
async def binance_http_client(fake_binance: FakeBinance) -> AsyncIterator[httpx2.AsyncClient]:
    async with fake_binance.open_http_client() as http_client:
        yield http_client


@pytest.fixture
def binance_client(binance_http_client: httpx2.AsyncClient) -> BinanceClient:
    return BinanceClient(binance_http_client, Market.PERP)


@pytest.fixture
async def admin_client(
    api: FastAPI, client: httpx2.AsyncClient, database_session: AsyncSession, binance_http_client: httpx2.AsyncClient
) -> httpx2.AsyncClient:
    """`client`, logged in as an admin. Its app asks `fake_binance`."""
    api.dependency_overrides[get_binance_clients] = lambda: create_binance_clients(binance_http_client)
    password_hash = await hash_password(FAKE_PASSWORD)
    await create_user(database_session, email=FAKE_EMAIL, password_hash=password_hash, role=Role.ADMIN)
    await database_session.commit()

    response = await client.post("/auth/login", json={"email": FAKE_EMAIL, "password": FAKE_PASSWORD}, headers=ORIGIN_HEADERS)
    response.raise_for_status()
    return client
