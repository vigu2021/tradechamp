import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.crud import insert_or_reactivate_instrument_unless_active, update_load_problem
from app.market_data.models import Instrument, LoadProblem, Market
from tests.market_data.instruments import add_usdt_instrument

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("market", list(Market))
async def test_a_new_instrument_is_active_and_not_ready(database_session: AsyncSession, market: Market) -> None:
    """Also fails if a market is added to `Market` without a migration updating the database's CHECK."""
    instrument_id = await _insert_btcusdt(database_session, market)

    instrument = await database_session.get_one(Instrument, instrument_id)
    assert (instrument.symbol, instrument.base_asset, instrument.quote_asset) == ("BTCUSDT", "BTC", "USDT")
    assert instrument.market is market
    assert (instrument.is_active, instrument.is_ready, instrument.load_problem) == (True, False, None)


async def test_a_symbol_can_have_letters_outside_a_to_z(database_session: AsyncSession) -> None:
    """Binance trades some."""
    instrument = await add_usdt_instrument(database_session, "币安人生", Market.SPOT)

    assert instrument.symbol == "币安人生USDT"


async def test_an_active_instrument_is_left_as_it_is(database_session: AsyncSession, instrument: Instrument) -> None:
    assert await _insert_btcusdt(database_session, Market.SPOT) is None

    await database_session.refresh(instrument)
    assert (instrument.is_active, instrument.is_ready) == (True, True)


async def test_a_removed_instrument_is_switched_back_on_and_has_to_catch_up(database_session: AsyncSession, instrument: Instrument) -> None:
    await update_load_problem(database_session, instrument.id, LoadProblem.FAILED)
    instrument.is_active = False
    await database_session.commit()

    assert await _insert_btcusdt(database_session, Market.SPOT) == instrument.id

    await database_session.refresh(instrument)
    assert (instrument.is_active, instrument.is_ready, instrument.load_problem) == (True, False, None)


async def test_spot_and_perp_are_different_instruments(database_session: AsyncSession, instrument: Instrument) -> None:
    perp_id = await _insert_btcusdt(database_session, Market.PERP)

    assert perp_id not in {None, instrument.id}


@pytest.mark.parametrize("load_problem", list(LoadProblem))
async def test_every_problem_can_be_noted(database_session: AsyncSession, instrument: Instrument, load_problem: LoadProblem) -> None:
    """Also fails if one is added to `LoadProblem` without a migration updating the database's CHECK."""
    await update_load_problem(database_session, instrument.id, load_problem)

    await database_session.refresh(instrument)
    assert instrument.load_problem is load_problem


async def _insert_btcusdt(database_session: AsyncSession, market: Market) -> int | None:
    return await insert_or_reactivate_instrument_unless_active(
        database_session, symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", market=market
    )
