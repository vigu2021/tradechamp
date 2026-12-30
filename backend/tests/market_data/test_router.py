from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import anyio
import httpx2
import pytest
from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import to_utc
from app.market_data.models import Candle, Instrument, LoadProblem, Market
from app.market_data.service import save_candles
from app.market_data.types import MINUTE_LENGTH, MinuteCandle
from app.market_data.worker_signals import renew_heartbeat
from tests.market_data.instruments import add_usdt_instrument
from tests.market_data.minute_candles import minute_candle
from tests.support.fake_binance import FakeBinance
from tests.support.helpers import FAKE_EMAIL, FAKE_PASSWORD, ORIGIN_HEADERS, assert_error, sign_up

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))
A_DAY: Final = timedelta(hours=24)
LARGEST_POSTGRES_BIGINT: Final = 9_223_372_036_854_775_807
API_WIDE_ERROR_STATUSES: Final = {"400", "413", "500"}


@pytest.mark.parametrize("path", ["/market-data/instruments", "/market-data/instruments/1/candles"])
async def test_both_routes_need_a_login(client: httpx2.AsyncClient, path: str) -> None:
    assert_error(await client.get(path, params=_candle_params()), 401, "not_authenticated")


async def test_the_list_has_each_instruments_history_and_prices(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    """The newest candle is long before today, and the 24 hours still count back from it."""
    newest_open_time = MIDNIGHT + A_DAY + MINUTE_LENGTH
    candles = [
        minute_candle(MIDNIGHT, price=100),
        minute_candle(MIDNIGHT + MINUTE_LENGTH, price=200),
        minute_candle(MIDNIGHT + 2 * MINUTE_LENGTH, price=300),
        minute_candle(newest_open_time, price=400),
    ]
    await save_candles(database_session, instrument.id, candles)

    response = await logged_in_client.get("/market-data/instruments")

    assert response.json() == [
        {
            "id": instrument.id,
            "symbol": "BTCUSDT",
            "base_asset": "BTC",
            "quote_asset": "USDT",
            "market": "spot",
            "oldest_open_time": "2026-12-01T00:00:00Z",
            "newest_open_time": "2026-12-02T00:01:00Z",
            "last_price": "400",
            "price_24h_ago": "200",
        }
    ]


async def test_a_missing_minute_24h_ago_falls_back_to_the_one_before(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    candles = [
        minute_candle(MIDNIGHT, price=100),
        minute_candle(MIDNIGHT + 9 * MINUTE_LENGTH, price=200),
        minute_candle(MIDNIGHT + A_DAY + 5 * MINUTE_LENGTH, price=300),
    ]
    await save_candles(database_session, instrument.id, candles)

    [listed_instrument] = (await logged_in_client.get("/market-data/instruments")).json()

    assert listed_instrument["price_24h_ago"] == "100"


async def test_an_instrument_younger_than_a_day_has_no_price_24h_ago(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    candles = [minute_candle(MIDNIGHT), minute_candle(MIDNIGHT + A_DAY - MINUTE_LENGTH, price=200)]
    await save_candles(database_session, instrument.id, candles)

    [listed_instrument] = (await logged_in_client.get("/market-data/instruments")).json()

    assert listed_instrument["last_price"] == "200"
    assert listed_instrument["price_24h_ago"] is None


async def test_the_list_keeps_the_order_and_leaves_out_instruments_the_chart_cannot_show(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession
) -> None:
    """The first and last have no candles yet, and must not take the prices of the one that has."""
    first = await add_usdt_instrument(database_session, "BTC", Market.SPOT)
    perp = await add_usdt_instrument(database_session, "BTC", Market.PERP)
    inactive = await add_usdt_instrument(database_session, "DOGE", Market.SPOT)
    await add_usdt_instrument(database_session, "SOL", Market.SPOT, is_ready=False)
    await add_usdt_instrument(database_session, "AAVE", Market.SPOT)
    inactive.is_active = False
    await save_candles(database_session, perp.id, [minute_candle(MIDNIGHT, price=100)])
    await database_session.commit()
    # Without an order, Postgres reads a changed row last.
    first.is_active = False
    await database_session.commit()
    first.is_active = True
    await database_session.commit()

    listed_instruments = (await logged_in_client.get("/market-data/instruments")).json()

    assert [(listed["symbol"], listed["market"], listed["last_price"], listed["newest_open_time"]) for listed in listed_instruments] == [
        ("BTCUSDT", "spot", None, None),
        ("BTCUSDT", "perp", "100", "2026-12-01T00:00:00Z"),
        ("AAVEUSDT", "spot", None, None),
    ]


async def test_candles_are_the_last_ones_before_until_oldest_first(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    await save_candles(database_session, instrument.id, [minute_candle(MIDNIGHT + n * MINUTE_LENGTH, price=100 + n) for n in range(20)])

    # 07:15 in Bangkok is 00:15 UTC, where the candle of 00:15 starts, so it is left out.
    response = await _get_candles(logged_in_client, instrument, timeframe="5m", until="2026-12-01T07:15:00+07:00", count=2)

    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == [
        {"open_time": "2026-12-01T00:05:00Z", "open": "105", "high": "110", "low": "104", "close": "109", "volume": "5"},
        {"open_time": "2026-12-01T00:10:00Z", "open": "110", "high": "115", "low": "109", "close": "114", "volume": "5"},
    ]


async def test_prices_are_plain_text_without_trailing_zeros(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    candle = MinuteCandle(
        open_time=MIDNIGHT,
        open=Decimal("49249.96000000"),
        high=Decimal("50000.00000000"),
        low=Decimal("0.000000012345678901"),
        close=Decimal("0.00000063"),
        volume=Decimal("0E-8"),
    )
    await save_candles(database_session, instrument.id, [candle])

    [read_candle] = (await _get_candles(logged_in_client, instrument, until=(MIDNIGHT + MINUTE_LENGTH).isoformat())).json()

    assert read_candle == {
        "open_time": "2026-12-01T00:00:00Z",
        "open": "49249.96",
        "high": "50000",
        "low": "0.000000012345678901",
        "close": "0.00000063",
        "volume": "0",
    }


@pytest.mark.parametrize("missing_column", ["is_active", "is_ready"])
async def test_an_unknown_inactive_or_unready_instrument_is_not_found(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument, missing_column: str
) -> None:
    unknown_id = instrument.id + 1
    assert_error(
        await logged_in_client.get(f"/market-data/instruments/{unknown_id}/candles", params=_candle_params()), 404, "instrument_not_found"
    )

    setattr(instrument, missing_column, False)
    await database_session.commit()

    assert_error(await _get_candles(logged_in_client, instrument), 404, "instrument_not_found")


@pytest.mark.parametrize(
    "accepted_params",
    [
        {"until": "1970-01-01T00:00:00Z"},
        {"until": "2100-01-01T00:00:00Z"},
        {"count": 1},
        {"count": 1000},
        {"timeframe": "1d", "count": 1000},
    ],
    ids=str,
)
async def test_the_furthest_allowed_inputs_work(
    logged_in_client: httpx2.AsyncClient, instrument: Instrument, accepted_params: dict[str, str | int]
) -> None:
    response = await _get_candles(logged_in_client, instrument, **accepted_params)

    assert response.status_code == 200


@pytest.mark.parametrize(
    "refused_params",
    [
        {"until": "1969-12-31T23:59:59Z"},
        {"until": "2100-01-01T00:00:01Z"},
        {"until": "9999-12-31T23:59:59-14:00"},
        {"until": "2026-12-01T00:00:00"},
        {"count": 0},
        {"count": 1001},
        {"timeframe": "2h"},
    ],
    ids=str,
)
async def test_inputs_past_the_limits_are_refused(
    logged_in_client: httpx2.AsyncClient, instrument: Instrument, refused_params: dict[str, str | int]
) -> None:
    assert_error(await _get_candles(logged_in_client, instrument, **refused_params), 422, "validation_error")


@pytest.mark.parametrize(
    ("instrument_id", "http_status", "code"),
    [
        (0, 422, "validation_error"),
        (LARGEST_POSTGRES_BIGINT, 404, "instrument_not_found"),
        (LARGEST_POSTGRES_BIGINT + 1, 422, "validation_error"),
    ],
)
async def test_an_id_postgres_cannot_hold_is_refused(
    logged_in_client: httpx2.AsyncClient, instrument_id: int, http_status: int, code: str
) -> None:
    response = await logged_in_client.get(f"/market-data/instruments/{instrument_id}/candles", params=_candle_params())

    assert_error(response, http_status, code)


async def test_the_watchlist_has_every_followed_instrument_and_its_progress(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, valkey_client: Redis
) -> None:
    waiting = await add_usdt_instrument(database_session, "BTC", Market.PERP, is_ready=False)
    ready = await add_usdt_instrument(database_session, "BTC", Market.SPOT)
    removed = await add_usdt_instrument(database_session, "DOGE", Market.SPOT)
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
    instrument = await add_usdt_instrument(database_session, "BTC", Market.SPOT)
    instrument.load_problem = LoadProblem.NOT_TRADING
    await database_session.commit()

    [listed_instrument] = (await admin_client.get("/market-data/watchlist")).json()

    assert (listed_instrument["status"], listed_instrument["is_trading"]) == ("not_updating", False)


async def test_the_available_pairs_are_the_usdt_pairs_of_both_markets(admin_client: httpx2.AsyncClient, fake_binance: FakeBinance) -> None:
    other_pair = {"symbol": "ETHBTC", "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING"}
    usdt_pair = {"symbol": "ETHUSDT", "baseAsset": "ETH", "quoteAsset": "USDT", "status": "TRADING"}
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [other_pair, usdt_pair]})]

    response = await admin_client.get("/market-data/watchlist/available")

    assert response.json() == [
        {"symbol": "ETHUSDT", "base_asset": "ETH", "quote_asset": "USDT", "market": "spot"},
        {"symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT", "market": "perp"},
        {"symbol": "TSLAUSDT", "base_asset": "TSLA", "quote_asset": "USDT", "market": "perp"},
    ]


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
    assert (await _add(admin_client, "BTCUSDT", "spot")).status_code == 204

    [listed_instrument] = (await admin_client.get("/market-data/watchlist")).json()
    assert (listed_instrument["id"], listed_instrument["is_ready"]) == (instrument.id, False)
    assert listed_instrument["oldest_open_time"] == "2026-12-01T00:00:00Z"
    assert (await admin_client.get("/market-data/instruments")).json() == []
    assert await valkey_client.lrange("candle_worker:added_instruments", 0, -1) == [str(instrument.id)]


@pytest.mark.parametrize(
    ("symbol", "market"),
    [("NOPEUSDT", "spot"), ("BTTUSDT", "spot"), ("PEPEUSDT", "perp"), ("BTCUSDT_270326", "perp"), ("btcusdt", "spot"), ("ETHBTC", "spot")],
    ids=["unknown", "stopped", "other market", "dated future", "lowercase", "not in USDT"],
)
async def test_only_an_available_pair_can_be_added(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, fake_binance: FakeBinance, symbol: str, market: str
) -> None:
    if symbol == "ETHBTC":
        listed_symbol = {"symbol": symbol, "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING"}
        fake_binance.failures = [httpx2.Response(200, json={"symbols": [listed_symbol]})]

    assert_error(await _add(admin_client, symbol, market), 409, "symbol_not_trading")

    assert (await database_session.scalars(select(Instrument))).all() == []


async def test_adding_works_while_valkey_cannot_take_the_message(
    admin_client: httpx2.AsyncClient, database_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail_in_valkey(*_: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr("app.market_data.worker_signals.announce_added_instrument", fail_in_valkey)

    assert (await _add(admin_client, "BTCUSDT", "spot")).status_code == 204

    assert (await database_session.scalars(select(Instrument.symbol))).all() == ["BTCUSDT"]


@pytest.mark.parametrize("is_adding", [True, False], ids=["add", "list"])
async def test_a_slow_binance_is_given_up_on(
    admin_client: httpx2.AsyncClient, fake_binance: FakeBinance, monkeypatch: pytest.MonkeyPatch, is_adding: bool
) -> None:
    async def never_answer(_request: httpx2.Request) -> None:
        await anyio.sleep_forever()

    monkeypatch.setattr("app.market_data.service.MAX_BINANCE_WAIT_SECONDS", 0.05)
    fake_binance.before_answering = never_answer

    response = await (_add(admin_client, "BTCUSDT", "spot") if is_adding else admin_client.get("/market-data/watchlist/available"))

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
        body = {"symbol": "BTCUSDT", "market": "spot"} if method == "POST" else None
        assert_error(await client.request(method, path, json=body, headers=ORIGIN_HEADERS), http_status, code)


@pytest.mark.parametrize(
    ("path", "error_statuses"),
    [
        ("/market-data/instruments", {"401", "503"}),
        ("/market-data/instruments/{instrument_id}/candles", {"401", "404", "422", "503"}),
        ("/market-data/watchlist", {"401", "403", "503"}),
        ("/market-data/watchlist/available", {"401", "403", "503"}),
    ],
)
async def test_the_api_docs_list_the_errors(api: FastAPI, path: str, error_statuses: set[str]) -> None:
    documented_statuses = set(api.openapi()["paths"][path]["get"]["responses"])

    assert documented_statuses == {"200"} | error_statuses | API_WIDE_ERROR_STATUSES


async def _get_candles(client: httpx2.AsyncClient, instrument: Instrument, **changed_params: str | int) -> httpx2.Response:
    return await client.get(f"/market-data/instruments/{instrument.id}/candles", params=_candle_params(**changed_params))


def _candle_params(**changed_params: str | int) -> dict[str, str | int]:
    return {"timeframe": "1m", "until": MIDNIGHT.isoformat(), "count": 10, **changed_params}


async def _add(client: httpx2.AsyncClient, symbol: str, market: str) -> httpx2.Response:
    return await client.post("/market-data/watchlist", json={"symbol": symbol, "market": market}, headers=ORIGIN_HEADERS)


async def _remove(client: httpx2.AsyncClient, instrument_id: int) -> httpx2.Response:
    return await client.delete(f"/market-data/watchlist/{instrument_id}", headers=ORIGIN_HEADERS)
