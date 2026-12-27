from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_utc
from app.market_data.binance import BinanceClient
from app.market_data.models import Instrument, Market
from app.market_data.service import find_or_create_instrument
from tests.market_data.fake_clock import FakeClock
from tests.support.fake_binance import FakeBinance, recorded_rows


@pytest.fixture
async def instrument(database_session: AsyncSession) -> Instrument:
    return await find_or_create_instrument(database_session, symbol="BTCUSDT", market=Market.SPOT)


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    clock = FakeClock()
    monkeypatch.setattr("app.market_data.binance.current_time", clock.current_time)
    monkeypatch.setattr("app.market_data.binance.sleep", clock.sleep)
    return clock


@pytest.fixture
def fake_binance() -> FakeBinance:
    """BTCUSDT on spot from 12:20 to 14:19 on 2023-03-24, with Binance's own gap from 12:40 to 13:59: 40 candles.

    At 14:21 the last one ended 60 seconds ago.
    """
    return FakeBinance(rows=recorded_rows("btcusdt_spot_around_a_gap.json"), now=to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC)))


@pytest.fixture
async def binance_client(fake_binance: FakeBinance, fake_clock: FakeClock) -> AsyncIterator[BinanceClient]:
    """Asks `fake_binance`, and waits on `fake_clock`."""
    assert fake_clock.sleeps == []
    async with fake_binance.open_http_client() as http_client:
        yield BinanceClient(http_client)
