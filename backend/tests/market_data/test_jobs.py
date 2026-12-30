from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx2
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from app.core.errors.codes import AppError
from app.core.time import UtcDateTime, to_utc
from app.market_data.errors import MarketDataError
from app.market_data.jobs import BackfillRequest, backfill_candles
from app.market_data.models import Candle, Instrument, Market
from app.market_data.types import SavedRange
from tests.support.fake_binance import FakeBinance, milliseconds

pytestmark = pytest.mark.anyio

# The recorded candles that `fake_binance` serves.
FIRST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 12, 20, tzinfo=UTC))
NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
BTCUSDT_SPOT: Final = BackfillRequest(symbol="BTCUSDT", market=Market.SPOT, start=FIRST_OPEN_TIME - timedelta(days=1))


class LoadStoppedError(Exception):
    """Raised by a test's `show_progress`, to stop a load halfway."""


@pytest.fixture(autouse=True)
def small_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.market_data.binance.client.MAX_CANDLES_PER_PAGE", 10)


async def test_a_first_load_saves_everything_oldest_page_first(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """Also crosses Binance's own gap, which must not look like the end."""
    saved_ranges = await _backfill(database_session_factory, fake_binance)

    assert [saved_range.oldest_open_time for saved_range in saved_ranges] == [FIRST_OPEN_TIME] * 4
    assert [f"{saved_range.newest_open_time:%H:%M}" for saved_range in saved_ranges] == ["12:29", "12:39", "14:09", "14:19"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_stopped_load_continues_where_it_stopped(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance, stop_after_pages=1)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[:10]

    saved_ranges = await _backfill(database_session_factory, fake_binance)

    assert [saved_range.oldest_open_time for saved_range in saved_ranges] == [FIRST_OPEN_TIME] * 3
    assert [f"{saved_range.newest_open_time:%H:%M}" for saved_range in saved_ranges] == ["12:39", "14:09", "14:19"]
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_finished_load_only_catches_up(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)
    fake_binance.requests.clear()

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    saved_ranges = await _backfill(database_session_factory, fake_binance)

    assert saved_ranges == [SavedRange(oldest_open_time=FIRST_OPEN_TIME, newest_open_time=NEWEST_OPEN_TIME)]
    first_missing_minute = str(milliseconds(to_utc(datetime(2023, 3, 24, 14, 15, tzinfo=UTC))))
    assert fake_binance.candle_requests()[0].url.params["startTime"] == first_missing_minute
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_load_one_minute_behind_saves_that_minute(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[:-1]

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_an_earlier_start_loads_nothing_older(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    start = to_utc(datetime(2023, 3, 24, 14, 0, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, start=start))

    await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-20:]


async def test_candles_before_the_start_are_left_out(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    start = to_utc(datetime(2023, 3, 24, 14, 0, tzinfo=UTC))

    await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, start=start))

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[-20:]


async def test_a_later_start_leaves_no_hole_after_the_saved_candles(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance, stop_after_pages=1)

    await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, start=NEWEST_OPEN_TIME))

    assert await _saved_open_times(database_session) == _open_times(fake_binance)


async def test_a_minute_that_ends_during_the_load_waits_for_the_next_one(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """Or it could be saved half built."""
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))

    def let_time_pass_during_the_load(request: httpx2.Request) -> None:
        if request.url.path.endswith("/klines"):
            fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))

    fake_binance.before_answering = let_time_pass_during_the_load

    await _backfill(database_session_factory, fake_binance)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)[:-5]

    await _backfill(database_session_factory, fake_binance)
    assert await _saved_open_times(database_session) == _open_times(fake_binance)


@pytest.mark.parametrize("market", list(Market))
async def test_a_load_that_is_up_to_date_asks_for_no_candles(
    fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession], market: Market
) -> None:
    """Futures would refuse a start after the end."""
    request = replace(BTCUSDT_SPOT, market=market)
    await _backfill(database_session_factory, fake_binance, request)
    fake_binance.requests.clear()
    shown_ranges: list[SavedRange] = []

    async with fake_binance.open_http_client() as http_client:
        everything_saved = await backfill_candles(database_session_factory, http_client, request, show_progress=shown_ranges.append)

    assert everything_saved == SavedRange(oldest_open_time=FIRST_OPEN_TIME, newest_open_time=NEWEST_OPEN_TIME)
    assert shown_ranges == []
    assert fake_binance.candle_requests() == []


async def test_a_coin_without_a_finished_candle_saves_none(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = FIRST_OPEN_TIME

    assert await _backfill(database_session_factory, fake_binance) == []
    assert await _saved_open_times(database_session) == []


@pytest.mark.parametrize(
    ("symbol", "market"),
    [("NOPEUSDT", Market.SPOT), ("BTCUSDT_270326", Market.PERP), ("BTTUSDT", Market.SPOT)],
    ids=["unknown", "dated future", "not trading"],
)
async def test_a_refused_symbol_saves_nothing_not_even_the_instrument(
    database_session: AsyncSession,
    fake_binance: FakeBinance,
    database_session_factory: async_sessionmaker[AsyncSession],
    symbol: str,
    market: Market,
) -> None:
    with pytest.raises(AppError):
        await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, symbol=symbol, market=market))

    assert await database_session.scalar(select(func.count()).select_from(Instrument)) == 0
    assert fake_binance.candle_requests() == []


async def test_a_coin_that_stopped_trading_keeps_its_candles_and_gets_no_new_ones(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 16, tzinfo=UTC))
    await _backfill(database_session_factory, fake_binance)
    saved_before = await _saved_open_times(database_session)

    fake_binance.now = to_utc(datetime(2023, 3, 24, 14, 21, tzinfo=UTC))
    stopped_symbol = {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "BREAK"}
    fake_binance.failures = [httpx2.Response(200, json={"symbols": [stopped_symbol]})]
    with pytest.raises(AppError) as raised:
        await _backfill(database_session_factory, fake_binance)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_TRADING
    assert await _saved_open_times(database_session) == saved_before


async def test_an_impossible_candle_stops_the_load_and_none_of_its_page_is_saved(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """So the hole is at the end, and the next run finds it."""
    fake_binance.rows[25][2] = "1.00000000"

    with pytest.raises(IntegrityError):
        await _backfill(database_session_factory, fake_binance)

    assert await _saved_open_times(database_session) == _open_times(fake_binance)[:20]


async def test_no_transaction_is_open_during_a_request(
    database_connection: AsyncConnection, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    """A session of the test's factory opens a savepoint, so an open one shows as a nested transaction."""
    was_open_during_request = []

    def look_for_a_transaction(_request: httpx2.Request) -> None:
        was_open_during_request.append(database_connection.in_nested_transaction())

    fake_binance.before_answering = look_for_a_transaction

    await _backfill(database_session_factory, fake_binance)

    assert was_open_during_request
    assert not any(was_open_during_request)


async def test_each_instrument_is_loaded_on_its_own(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance)
    assert {request.url.host for request in fake_binance.requests} == {"api.binance.com"}
    fake_binance.requests.clear()

    await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, market=Market.PERP))
    assert {request.url.host for request in fake_binance.requests} == {"fapi.binance.com"}

    candle_counts = await database_session.scalars(select(func.count(Candle.open_time)).group_by(Candle.instrument_id))
    assert list(candle_counts) == [len(fake_binance.rows)] * 2


async def test_a_load_saves_both_halves_of_the_pair(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await _backfill(database_session_factory, fake_binance, BTCUSDT_SPOT)

    instrument = (await database_session.scalars(select(Instrument))).one()
    assert (instrument.base_asset, instrument.quote_asset) == ("BTC", "USDT")


async def test_a_load_takes_a_symbol_as_typed(
    database_session: AsyncSession, fake_binance: FakeBinance, database_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    assert await _backfill(database_session_factory, fake_binance, replace(BTCUSDT_SPOT, symbol=" btcusdt "))

    assert (await database_session.scalars(select(Instrument.symbol))).all() == ["BTCUSDT"]
    assert {request.url.params["symbol"] for request in fake_binance.candle_requests()} == {"BTCUSDT"}


async def _backfill(
    database_session_factory: async_sessionmaker[AsyncSession],
    fake_binance: FakeBinance,
    request: BackfillRequest = BTCUSDT_SPOT,
    *,
    stop_after_pages: int | None = None,
) -> list[SavedRange]:
    """Returns the saved range after each page. Stops as Ctrl+C would: right after a page, by an exception."""
    saved_ranges: list[SavedRange] = []

    def record_progress(saved_range: SavedRange) -> None:
        saved_ranges.append(saved_range)
        if len(saved_ranges) == stop_after_pages:
            raise LoadStoppedError

    async with fake_binance.open_http_client() as http_client:
        with suppress(LoadStoppedError):
            everything_saved = await backfill_candles(database_session_factory, http_client, request, show_progress=record_progress)
            if saved_ranges:
                assert everything_saved == saved_ranges[-1]
    return saved_ranges


def _open_times(fake_binance: FakeBinance) -> list[int]:
    return [int(row[0]) for row in fake_binance.rows]


async def _saved_open_times(database_session: AsyncSession) -> list[int]:
    """In Binance's milliseconds, oldest first."""
    open_times: list[UtcDateTime] = list(await database_session.scalars(select(Candle.open_time).order_by(Candle.open_time)))
    return [milliseconds(open_time) for open_time in open_times]
