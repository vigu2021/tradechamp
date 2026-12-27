from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import httpx2
import pytest

from app.core.errors.codes import AppError
from app.core.time import UtcDateTime, to_utc
from app.market_data.binance import RETRY_WAITS_SECONDS, BinanceClient
from app.market_data.errors import MarketDataError, SymbolNotTradingError
from app.market_data.models import Market
from app.market_data.schemas import MinuteCandle
from tests.market_data.conftest import FakeClock
from tests.support.fake_binance import FakeBinance, recorded_rows

pytestmark = pytest.mark.anyio

NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
NEWEST_END: Final = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))


async def test_a_candle_keeps_every_decimal(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.rows = recorded_rows("pepeusdt_spot_first_minutes.json")

    fake_binance.now = to_utc(datetime(2023, 5, 5, 19, tzinfo=UTC))

    candles = await binance_client.fetch_newest_finished_candles("PEPEUSDT", Market.SPOT)

    assert candles[0] == MinuteCandle(
        open_time=to_utc(datetime(2023, 5, 5, 18, 0, tzinfo=UTC)),
        open=Decimal("0.00000197"),
        high=Decimal("0.00000439"),
        low=Decimal("0.00000197"),
        close=Decimal("0.00000328"),
        volume=Decimal("2528071947060.00"),
    )


@pytest.mark.parametrize(
    ("seconds_since_end", "is_included"),
    [(-30, False), (2, False), (59.999, False), (60, True)],
    ids=["running", "2 s", "59.999 s", "60 s"],
)
async def test_a_candle_counts_as_finished_60_seconds_after_its_end(
    binance_client: BinanceClient, fake_binance: FakeBinance, seconds_since_end: float, is_included: bool
) -> None:
    fake_binance.now = NEWEST_END + timedelta(seconds=seconds_since_end)

    newest_page = await binance_client.fetch_newest_finished_candles("BTCUSDT", Market.SPOT)
    later_page = await binance_client.fetch_finished_candles_from("BTCUSDT", Market.SPOT, NEWEST_OPEN_TIME)

    assert (newest_page[-1].open_time == NEWEST_OPEN_TIME) is is_included
    assert len(later_page) == int(is_included)


async def test_a_minute_that_ends_between_the_two_requests_is_left_out(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.now = NEWEST_END + timedelta(seconds=59)

    def let_time_pass_before_the_candles(request: httpx2.Request) -> None:
        if request.url.path.endswith("/klines"):
            fake_binance.now = NEWEST_END + timedelta(minutes=5)

    fake_binance.before_answering = let_time_pass_before_the_candles

    candles = await binance_client.fetch_newest_finished_candles("BTCUSDT", Market.SPOT)

    assert candles[-1].open_time == NEWEST_OPEN_TIME - timedelta(minutes=1)


async def test_the_candles_before_a_minute_leave_that_minute_out(binance_client: BinanceClient) -> None:
    candles = await binance_client.fetch_candles_before("BTCUSDT", Market.SPOT, NEWEST_OPEN_TIME)

    assert candles[-1].open_time == NEWEST_OPEN_TIME - timedelta(minutes=1)


@pytest.mark.parametrize(("symbol", "market"), [("BTCUSDT", Market.SPOT), ("BTCUSDT", Market.PERP), ("TSLAUSDT", Market.PERP)])
async def test_a_trading_symbol_is_accepted(binance_client: BinanceClient, symbol: str, market: Market) -> None:
    await binance_client.check_symbol_is_trading(symbol, market)


@pytest.mark.parametrize(
    ("symbol", "market"),
    [("NOPEUSDT", Market.SPOT), ("NOPEUSDT", Market.PERP), ("BTCUSDT_270326", Market.PERP)],
    ids=["unknown on spot", "unknown on futures", "dated future"],
)
async def test_an_unknown_symbol_or_a_dated_future_is_not_found(binance_client: BinanceClient, symbol: str, market: Market) -> None:
    with pytest.raises(AppError) as raised:
        await binance_client.check_symbol_is_trading(symbol, market)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_FOUND


async def test_a_symbol_with_illegal_characters_is_not_found(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(400, json={"code": -1100, "msg": "Illegal characters found in parameter 'symbol'"})]

    with pytest.raises(AppError) as raised:
        await binance_client.check_symbol_is_trading("BTC/USDT", Market.SPOT)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_FOUND


@pytest.mark.parametrize(("symbol", "market", "status"), [("BTTUSDT", Market.SPOT, "BREAK"), ("FTTUSDT", Market.PERP, "SETTLING")])
async def test_a_symbol_that_is_not_trading_is_refused_with_its_status(
    binance_client: BinanceClient, symbol: str, market: Market, status: str
) -> None:
    with pytest.raises(SymbolNotTradingError) as raised:
        await binance_client.check_symbol_is_trading(symbol, market)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_TRADING
    assert (raised.value.symbol, raised.value.status) == (symbol, status)


async def test_requests_are_a_quarter_second_apart(binance_client: BinanceClient, fake_clock: FakeClock) -> None:
    for _ in range(3):
        await _fetch_before(binance_client)

    assert fake_clock.sleeps == [0, 0.25, 0.25]


@pytest.mark.parametrize(
    ("answer", "wait_seconds"),
    [
        (httpx2.Response(429, headers={"Retry-After": "120"}), 120),
        (httpx2.Response(418, headers={"Retry-After": "7"}), 7),
        (httpx2.Response(429), 60),
    ],
    ids=["429", "418", "not told how long"],
)
async def test_told_to_slow_down_it_waits_and_asks_again(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock, answer: httpx2.Response, wait_seconds: int
) -> None:
    fake_binance.failures = [answer]

    assert await _fetch_before(binance_client)

    assert fake_clock.sleeps == [0, wait_seconds]


async def test_told_to_wait_too_long_it_stops_and_says_how_long(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(418, headers={"Retry-After": "121"})]

    with pytest.raises(AppError) as raised:
        await _fetch_before(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert raised.value.retry_after_seconds == 121
    assert len(fake_binance.requests) == 1


async def test_told_to_slow_down_again_and_again_it_gives_up(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"}) for _ in range(10)]

    with pytest.raises(AppError) as raised:
        await _fetch_before(binance_client)

    assert raised.value.retry_after_seconds == 7
    assert len(fake_binance.requests) == 1 + len(RETRY_WAITS_SECONDS)


@pytest.mark.parametrize(
    "failure", [httpx2.Response(503), httpx2.Response(408), httpx2.ReadTimeout("slow"), httpx2.ConnectError("refused")], ids=repr
)
async def test_a_passing_failure_is_tried_again(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock, failure: httpx2.Response | httpx2.TransportError
) -> None:
    fake_binance.failures = [failure, failure]

    assert await _fetch_before(binance_client)

    assert fake_clock.sleeps == [0, 1, 2]


async def test_a_lasting_failure_is_given_up_after_5_retries(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    fake_binance.failures = [httpx2.ReadTimeout("slow") for _ in range(10)]

    with pytest.raises(AppError) as raised:
        await _fetch_before(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert fake_clock.sleeps == [0, 1, 2, 4, 8, 16]


@pytest.mark.parametrize(
    ("answer", "event"),
    [
        (httpx2.Response(400, json={"code": -1100, "msg": "Illegal characters"}), "binance_request_refused"),
        (httpx2.Response(403, text="<html>Forbidden</html>"), "binance_request_refused"),
        (httpx2.Response(200, text="<html>Maintenance</html>"), "binance_answer_unreadable"),
        (httpx2.Response(200, json=[[1679667540000, 1.5, 1.5, 1.5, 1.5, 1.5, 0, "0", 0, "0", "0", "0"]]), "binance_answer_unreadable"),
    ],
    ids=["refused request", "refused by a firewall", "not JSON", "prices as numbers"],
)
async def test_an_answer_that_makes_no_sense_stops_at_once_and_is_logged(
    binance_client: BinanceClient, fake_binance: FakeBinance, caplog: pytest.LogCaptureFixture, answer: httpx2.Response, event: str
) -> None:
    fake_binance.failures = [answer]

    with pytest.raises(AppError) as raised:
        await _fetch_before(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert len(fake_binance.requests) == 1
    assert event in caplog.text


async def _fetch_before(binance_client: BinanceClient, end: UtcDateTime = NEWEST_OPEN_TIME) -> list[MinuteCandle]:
    return await binance_client.fetch_candles_before("BTCUSDT", Market.SPOT, end)
