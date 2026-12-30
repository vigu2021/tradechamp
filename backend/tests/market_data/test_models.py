from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import psycopg.errors
import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import Candle, Instrument

pytestmark = pytest.mark.anyio

VALID_CANDLE: Final[dict[str, object]] = {
    "open_time": datetime(2026, 12, 1, 12, 40, tzinfo=UTC),
    "open": Decimal(100),
    "high": Decimal(110),
    "low": Decimal(90),
    "close": Decimal(105),
    "volume": Decimal(0),
}


async def test_postgres_accepts_a_valid_candle(database_session: AsyncSession, instrument: Instrument) -> None:
    await database_session.execute(insert(Candle).values(instrument_id=instrument.id, **VALID_CANDLE))


@pytest.mark.parametrize(
    ("changed_values", "constraint_name"),
    [
        ({"open_time": datetime(2026, 12, 1, 12, 40, 1, tzinfo=UTC)}, "candles_whole_minute_check"),
        ({"high": Decimal(104)}, "candles_price_range_check"),
        ({"high": Decimal(99), "close": Decimal(95)}, "candles_price_range_check"),
        ({"low": Decimal(101)}, "candles_price_range_check"),
        ({"low": Decimal(96), "close": Decimal(95)}, "candles_price_range_check"),
        ({"high": Decimal("NaN")}, "candles_price_range_check"),
        ({"high": Decimal("Infinity")}, "candles_price_range_check"),
        ({"low": Decimal(0)}, "candles_price_range_check"),
        ({"volume": Decimal(-1)}, "candles_volume_range_check"),
        ({"volume": Decimal("NaN")}, "candles_volume_range_check"),
        ({"volume": Decimal("Infinity")}, "candles_volume_range_check"),
    ],
    ids=[
        "not a whole minute",
        "high below close",
        "high below open",
        "low above open",
        "low above close",
        "price not a number",
        "infinite price",
        "zero price",
        "negative volume",
        "volume not a number",
        "infinite volume",
    ],
)
async def test_postgres_refuses_an_impossible_candle(
    database_session: AsyncSession, instrument: Instrument, changed_values: dict[str, object], constraint_name: str
) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(insert(Candle).values(instrument_id=instrument.id, **(VALID_CANDLE | changed_values)))

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == constraint_name


@pytest.mark.parametrize(
    ("symbol", "market", "constraint_name"),
    [
        ("btcusdt", "spot", "instruments_symbol_normalized_check"),
        (" BTCUSDT", "spot", "instruments_symbol_normalized_check"),
        ("", "spot", "instruments_symbol_normalized_check"),
        ("BTCUSDT", "futures", "instruments_market_check"),
    ],
    ids=["lowercase", "leading space", "empty", "unknown market"],
)
async def test_postgres_refuses_a_malformed_instrument(
    database_session: AsyncSession, symbol: str, market: str, constraint_name: str
) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO instruments (symbol, base_asset, quote_asset, market) VALUES (:symbol, 'BTC', 'USDT', :market)"),
            {"symbol": symbol, "market": market},
        )

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == constraint_name


async def test_postgres_refuses_an_unknown_problem(database_session: AsyncSession, instrument: Instrument) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(text("UPDATE instruments SET load_problem = 'tired' WHERE id = :id"), {"id": instrument.id})

    assert isinstance(raised.value.orig, psycopg.errors.CheckViolation)
    assert raised.value.orig.diag.constraint_name == "instruments_loadproblem_check"


@pytest.mark.usefixtures("instrument")
async def test_postgres_refuses_a_duplicate_instrument(database_session: AsyncSession) -> None:
    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(
            text("INSERT INTO instruments (symbol, base_asset, quote_asset, market) VALUES ('BTCUSDT', 'BTC', 'USDT', 'spot')")
        )

    assert isinstance(raised.value.orig, psycopg.errors.UniqueViolation)


async def test_postgres_refuses_to_delete_an_instrument_with_candles(database_session: AsyncSession, instrument: Instrument) -> None:
    await database_session.execute(insert(Candle).values(instrument_id=instrument.id, **VALID_CANDLE))

    with pytest.raises(DBAPIError) as raised:
        await database_session.execute(text("DELETE FROM instruments WHERE id = :id"), {"id": instrument.id})

    assert isinstance(raised.value.orig, psycopg.errors.ForeignKeyViolation)
