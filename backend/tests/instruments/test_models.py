import psycopg.errors
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.instruments.models import Instrument

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("symbol", "market", "constraint_name"),
    [
        ("btcusdt", "perp", "instruments_symbol_normalized_check"),
        (" BTCUSDT", "perp", "instruments_symbol_normalized_check"),
        ("", "perp", "instruments_symbol_normalized_check"),
        ("BTCUSDT", "spot", "instruments_market_check"),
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
            text("INSERT INTO instruments (symbol, base_asset, quote_asset, market) VALUES ('BTCUSDT', 'BTC', 'USDT', 'perp')")
        )

    assert isinstance(raised.value.orig, psycopg.errors.UniqueViolation)
