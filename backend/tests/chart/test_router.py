from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.candles.service import save_candles
from app.candles.types import MINUTE_LENGTH, MinuteCandle
from app.core.time import to_utc
from app.instruments.models import Instrument, LoadProblem, Market
from tests.support.helpers import assert_error
from tests.support.instruments import add_usdt_instrument
from tests.support.minute_candles import minute_candle

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))
A_DAY: Final = timedelta(hours=24)
LARGEST_POSTGRES_BIGINT: Final = 9_223_372_036_854_775_807
API_WIDE_ERROR_STATUSES: Final = {"400", "413", "500"}


@pytest.mark.parametrize("path", ["/chart/instruments", "/chart/instruments/1/candles"])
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

    response = await logged_in_client.get("/chart/instruments")

    assert response.json() == [
        {
            "id": instrument.id,
            "symbol": "BTCUSDT",
            "base_asset": "BTC",
            "quote_asset": "USDT",
            "market": "perp",
            "is_trading": True,
            "oldest_open_time": "2026-12-01T00:00:00Z",
            "newest_open_time": "2026-12-02T00:01:00Z",
            "last_price": "400",
            "price_24h_ago": "200",
        }
    ]


async def test_the_list_says_when_binance_stopped_trading_a_coin(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    instrument.load_problem = LoadProblem.NOT_TRADING
    await database_session.commit()

    response = await logged_in_client.get("/chart/instruments")

    [listed_instrument] = response.json()
    assert listed_instrument["is_trading"] is False


async def test_a_missing_minute_24h_ago_falls_back_to_the_one_before(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    candles = [
        minute_candle(MIDNIGHT, price=100),
        minute_candle(MIDNIGHT + 9 * MINUTE_LENGTH, price=200),
        minute_candle(MIDNIGHT + A_DAY + 5 * MINUTE_LENGTH, price=300),
    ]
    await save_candles(database_session, instrument.id, candles)

    [listed_instrument] = (await logged_in_client.get("/chart/instruments")).json()

    assert listed_instrument["price_24h_ago"] == "100"


async def test_an_instrument_younger_than_a_day_has_no_price_24h_ago(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession, instrument: Instrument
) -> None:
    candles = [minute_candle(MIDNIGHT), minute_candle(MIDNIGHT + A_DAY - MINUTE_LENGTH, price=200)]
    await save_candles(database_session, instrument.id, candles)

    [listed_instrument] = (await logged_in_client.get("/chart/instruments")).json()

    assert listed_instrument["last_price"] == "200"
    assert listed_instrument["price_24h_ago"] is None


async def test_the_list_keeps_the_order_and_leaves_out_instruments_the_chart_cannot_show(
    logged_in_client: httpx2.AsyncClient, database_session: AsyncSession
) -> None:
    """The first and last have no candles yet, and must not take the prices of the one that has."""
    first = await add_usdt_instrument(database_session, "BTC", Market.PERP)
    second = await add_usdt_instrument(database_session, "ETH", Market.PERP)
    inactive = await add_usdt_instrument(database_session, "DOGE", Market.PERP)
    await add_usdt_instrument(database_session, "SOL", Market.PERP, is_ready=False)
    await add_usdt_instrument(database_session, "AAVE", Market.PERP)
    inactive.is_active = False
    await save_candles(database_session, second.id, [minute_candle(MIDNIGHT, price=100)])
    await database_session.commit()
    # Without an order, Postgres reads a changed row last.
    first.is_active = False
    await database_session.commit()
    first.is_active = True
    await database_session.commit()

    listed_instruments = (await logged_in_client.get("/chart/instruments")).json()

    assert [(listed["symbol"], listed["market"], listed["last_price"], listed["newest_open_time"]) for listed in listed_instruments] == [
        ("BTCUSDT", "perp", None, None),
        ("ETHUSDT", "perp", "100", "2026-12-01T00:00:00Z"),
        ("AAVEUSDT", "perp", None, None),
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
        await logged_in_client.get(f"/chart/instruments/{unknown_id}/candles", params=_candle_params()), 404, "instrument_not_found"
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
    response = await logged_in_client.get(f"/chart/instruments/{instrument_id}/candles", params=_candle_params())

    assert_error(response, http_status, code)


@pytest.mark.parametrize(
    ("path", "error_statuses"),
    [("/chart/instruments", {"401", "503"}), ("/chart/instruments/{instrument_id}/candles", {"401", "404", "422", "503"})],
)
async def test_the_api_docs_list_the_errors(api: FastAPI, path: str, error_statuses: set[str]) -> None:
    documented_statuses = set(api.openapi()["paths"][path]["get"]["responses"])

    assert documented_statuses == {"200"} | error_statuses | API_WIDE_ERROR_STATUSES


async def _get_candles(client: httpx2.AsyncClient, instrument: Instrument, **changed_params: str | int) -> httpx2.Response:
    return await client.get(f"/chart/instruments/{instrument.id}/candles", params=_candle_params(**changed_params))


def _candle_params(**changed_params: str | int) -> dict[str, str | int]:
    return {"timeframe": "1m", "until": MIDNIGHT.isoformat(), "count": 10, **changed_params}
