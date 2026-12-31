from datetime import UTC, datetime
from typing import Final

import anyio
import httpx2
import pytest
from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.models import Candle
from app.candles.service import save_candles
from app.candles.types import MINUTE_LENGTH
from app.core.time import to_utc
from app.instruments.models import Instrument, LoadProblem, Market
from app.instruments.worker_signals import renew_heartbeat
from tests.support.fake_binance import FakeBinance
from tests.support.helpers import FAKE_EMAIL, FAKE_PASSWORD, ORIGIN_HEADERS, assert_error, sign_up
from tests.support.instruments import add_usdt_instrument
from tests.support.minute_candles import minute_candle

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))
API_WIDE_ERROR_STATUSES: Final = {"400", "413", "500"}


async def test_the_watchlist_has_every_followed_instrument_and_its_progress(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, valkey_client: Redis
) -> None:
    waiting = await add_usdt_instrument(database_session, "BTC", Market.PERP, is_ready=False)
    ready = await add_usdt_instrument(database_session, "ETH", Market.PERP)
    removed = await add_usdt_instrument(database_session, "DOGE", Market.PERP)
    removed.is_active = False
    await save_candles(database_session, ready.id, [minute_candle(MIDNIGHT), minute_candle(MIDNIGHT + MINUTE_LENGTH)])
    await database_session.commit()
    await renew_heartbeat(valkey_client)

    response = await admin_client.get("/market-data/watchlist")

    assert response.headers["Cache-Control"] == "no-store"
    [listed_waiting, listed_ready] = response.json()
    assert listed_waiting == {
        "id": waiting.id,
        "symbol": "BTCUSDT",
        "base_asset": "BTC",
        "quote_asset": "USDT",
        "market": "perp",
        "is_ready": False,
        "is_trading": True,
        "oldest_open_time": None,
        "newest_open_time": None,
        "status": "waiting",
        "loaded_percent": 0,
    }
    assert (listed_ready["id"], listed_ready["is_ready"], listed_ready["status"]) == (ready.id, True, "behind")
    assert (listed_ready["oldest_open_time"], listed_ready["newest_open_time"]) == ("2026-12-01T00:00:00Z", "2026-12-01T00:01:00Z")


async def test_the_watchlist_says_when_no_worker_is_running(admin_client: httpx2.AsyncClient, database_session: AsyncSession) -> None:
    """And still that Binance stopped trading it."""
    instrument = await add_usdt_instrument(database_session, "BTC", Market.PERP)
    instrument.load_problem = LoadProblem.NOT_TRADING
    await database_session.commit()

    [listed_instrument] = (await admin_client.get("/market-data/watchlist")).json()

    assert (listed_instrument["status"], listed_instrument["is_trading"]) == ("not_updating", False)


async def test_only_usdt_pairs_are_available(admin_client: httpx2.AsyncClient, fake_binance: FakeBinance) -> None:
    other_pair = {"symbol": "ETHBTC", "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING", "contractType": "PERPETUAL"}
    usdt_pair = {"symbol": "ETHUSDT", "baseAsset": "ETH", "quoteAsset": "USDT", "status": "TRADING", "contractType": "PERPETUAL"}
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [other_pair, usdt_pair]})]

    response = await admin_client.get("/market-data/watchlist/available")

    assert response.json() == [{"symbol": "ETHUSDT", "base_asset": "ETH", "quote_asset": "USDT", "market": "perp"}]


async def test_adding_follows_the_instrument_and_tells_the_worker_once(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, valkey_client: Redis
) -> None:
    """Adding it again changes nothing."""
    for _ in range(2):
        assert (await _add(admin_client, "BTCUSDT", "perp")).status_code == 204

    instruments = await database_session.scalars(select(Instrument))
    instrument = instruments.one()
    assert (instrument.symbol, instrument.base_asset, instrument.quote_asset) == ("BTCUSDT", "BTC", "USDT")
    assert (instrument.market, instrument.is_active, instrument.is_ready) == (Market.PERP, True, False)
    assert await valkey_client.lrange("candle_worker:added_instruments", 0, -1) == [str(instrument.id)]


async def test_an_instrument_added_back_is_hidden_again_until_it_caught_up(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, valkey_client: Redis, instrument: Instrument
) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT)])
    await database_session.commit()

    assert (await _remove(admin_client, instrument.id)).status_code == 204
    assert (await admin_client.get("/market-data/watchlist")).json() == []
    assert (await _add(admin_client, "BTCUSDT", "perp")).status_code == 204

    [listed_instrument] = (await admin_client.get("/market-data/watchlist")).json()
    assert (listed_instrument["id"], listed_instrument["is_ready"]) == (instrument.id, False)
    assert listed_instrument["oldest_open_time"] == "2026-12-01T00:00:00Z"
    assert (await admin_client.get("/market-data/instruments")).json() == []
    assert await valkey_client.lrange("candle_worker:added_instruments", 0, -1) == [str(instrument.id)]


@pytest.mark.parametrize(
    "symbol",
    ["NOPEUSDT", "FTTUSDT", "BTCUSDT_270326", "btcusdt", "ETHBTC"],
    ids=["unknown", "stopped", "dated future", "lowercase", "not in USDT"],
)
async def test_only_an_available_pair_can_be_added(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, fake_binance: FakeBinance, symbol: str
) -> None:
    if symbol == "ETHBTC":
        listed_symbol = {"symbol": symbol, "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING", "contractType": "PERPETUAL"}
        fake_binance.failures = [httpx2.Response(200, json={"symbols": [listed_symbol]})]

    assert_error(await _add(admin_client, symbol, "perp"), 409, "symbol_not_trading")

    assert (await database_session.scalars(select(Instrument))).all() == []


async def test_adding_works_while_valkey_cannot_take_the_message(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail_in_valkey(*_: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr("app.instruments.worker_signals.announce_added_instrument", fail_in_valkey)

    assert (await _add(admin_client, "BTCUSDT", "perp")).status_code == 204

    assert (await database_session.scalars(select(Instrument.symbol))).all() == ["BTCUSDT"]


@pytest.mark.parametrize("is_adding", [True, False], ids=["add", "list"])
async def test_a_slow_binance_is_given_up_on(
    admin_client: httpx2.AsyncClient, fake_binance: FakeBinance, monkeypatch: pytest.MonkeyPatch, is_adding: bool
) -> None:
    async def never_answer(_request: httpx2.Request) -> None:
        await anyio.sleep_forever()

    monkeypatch.setattr("app.instruments.service.MAX_BINANCE_WAIT_SECONDS", 0.05)
    fake_binance.before_answering = never_answer

    response = await (_add(admin_client, "BTCUSDT", "perp") if is_adding else admin_client.get("/market-data/watchlist/available"))

    assert_error(response, 503, "exchange_unavailable")


async def test_told_to_slow_down_the_answer_says_how_long(admin_client: httpx2.AsyncClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "30"})]

    response = await admin_client.get("/market-data/watchlist/available")

    assert_error(response, 503, "exchange_unavailable")
    assert response.headers["Retry-After"] == "30"


async def test_removing_keeps_the_candles_and_works_twice(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT)])
    await database_session.commit()

    for _ in range(2):
        assert (await _remove(admin_client, instrument.id)).status_code == 204

    assert len((await database_session.scalars(select(Candle.open_time))).all()) == 1


@pytest.mark.parametrize("role", ["viewer", "visitor"])
async def test_only_an_admin_can_use_any_watchlist_route(api: FastAPI, client: httpx2.AsyncClient, role: str) -> None:
    """Finds the routes itself, so a new one is checked too. The Origin and body are right, so only the role can refuse them."""
    if role == "viewer":
        (await sign_up(client, FAKE_EMAIL, FAKE_PASSWORD)).raise_for_status()
    http_status, code = {"viewer": (403, "forbidden"), "visitor": (401, "not_authenticated")}[role]
    routes = [
        (method.upper(), path.format(instrument_id=1))
        for path, methods in api.openapi()["paths"].items()
        if path.startswith("/market-data/watchlist")
        for method in methods
    ]
    assert len(routes) == 4

    for method, path in routes:
        body = {"symbol": "BTCUSDT", "market": "perp"} if method == "POST" else None
        assert_error(await client.request(method, path, json=body, headers=ORIGIN_HEADERS), http_status, code)


@pytest.mark.parametrize(
    ("path", "error_statuses"),
    [("/market-data/watchlist", {"401", "403", "503"}), ("/market-data/watchlist/available", {"401", "403", "503"})],
)
async def test_the_api_docs_list_the_errors(api: FastAPI, path: str, error_statuses: set[str]) -> None:
    documented_statuses = set(api.openapi()["paths"][path]["get"]["responses"])

    assert documented_statuses == {"200"} | error_statuses | API_WIDE_ERROR_STATUSES


async def _add(client: httpx2.AsyncClient, symbol: str, market: str) -> httpx2.Response:
    return await client.post("/market-data/watchlist", json={"symbol": symbol, "market": market}, headers=ORIGIN_HEADERS)


async def _remove(client: httpx2.AsyncClient, instrument_id: int) -> httpx2.Response:
    return await client.delete(f"/market-data/watchlist/{instrument_id}", headers=ORIGIN_HEADERS)
