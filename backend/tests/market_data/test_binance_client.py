from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import anyio
import httpx2
import pytest

from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, to_utc
from app.market_data.binance_client import BinanceClient
from app.market_data.errors import MarketDataError
from app.market_data.models import Market
from app.market_data.schemas import MinuteCandle
from tests.market_data.fake_clock import FakeClock
from tests.support.fake_binance import FakeBinance, recorded_rows

pytestmark = pytest.mark.anyio

NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
NEWEST_END: Final = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))


async def test_a_candle_keeps_every_decimal(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.rows = recorded_rows("pepeusdt_spot_first_minutes.json")
    # Too long for a float, which the recorded values are not.
    fake_binance.rows[0][5] = "123456789012.12345678"
    fake_binance.now = to_utc(datetime(2023, 5, 5, 19, tzinfo=UTC))

    candles = await binance_client.fetch_finished_candles_from("PEPEUSDT", Market.SPOT, UNIX_EPOCH)

    assert candles[0] == MinuteCandle(
        open_time=to_utc(datetime(2023, 5, 5, 18, 0, tzinfo=UTC)),
        open=Decimal("0.00000197"),
        high=Decimal("0.00000439"),
        low=Decimal("0.00000197"),
        close=Decimal("0.00000328"),
        volume=Decimal("123456789012.12345678"),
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

    candles = await binance_client.fetch_finished_candles_from("BTCUSDT", Market.SPOT, NEWEST_OPEN_TIME)

    assert len(candles) == int(is_included)


async def test_a_minute_that_ends_between_two_requests_is_never_returned_half_built(
    binance_client: BinanceClient, fake_binance: FakeBinance
) -> None:
    fake_binance.now = NEWEST_OPEN_TIME + timedelta(seconds=30)
    fake_binance.rows[-1][5] = "1"

    def finish_the_minute_before_telling_the_time(request: httpx2.Request) -> None:
        if request.url.path.endswith("/time"):
            fake_binance.now = NEWEST_END + timedelta(seconds=60)
            fake_binance.rows[-1][5] = "5"

    fake_binance.before_answering = finish_the_minute_before_telling_the_time

    [candle] = await binance_client.fetch_finished_candles_from("BTCUSDT", Market.SPOT, NEWEST_OPEN_TIME)

    assert candle.volume == Decimal(5)


async def test_a_page_of_old_candles_does_not_ask_the_time_again(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    """Or a load of 5 years would take twice as long."""
    await _fetch_candles(binance_client)
    fake_binance.requests.clear()

    assert await _fetch_candles(binance_client)

    assert fake_binance.requests == fake_binance.candle_requests()


async def test_an_outdated_time_hides_no_finished_candle(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.now = NEWEST_OPEN_TIME
    await _fetch_candles(binance_client)

    fake_binance.now = NEWEST_END + timedelta(seconds=60)
    candles = await binance_client.fetch_finished_candles_from("BTCUSDT", Market.SPOT, NEWEST_OPEN_TIME)

    assert [candle.open_time for candle in candles] == [NEWEST_OPEN_TIME]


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


@pytest.mark.parametrize(("symbol", "refusal_code"), [("BTC/USDT", -1100), ("", -1105)], ids=["illegal characters", "empty"])
async def test_a_symbol_spot_cannot_read_is_not_found(
    binance_client: BinanceClient, fake_binance: FakeBinance, symbol: str, refusal_code: int
) -> None:
    fake_binance.failures = [httpx2.Response(400, json={"code": refusal_code, "msg": "Recorded without its text"})]

    with pytest.raises(AppError) as raised:
        await binance_client.check_symbol_is_trading(symbol, Market.SPOT)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_FOUND


@pytest.mark.parametrize(("symbol", "market", "status"), [("BTTUSDT", Market.SPOT, "BREAK"), ("FTTUSDT", Market.PERP, "SETTLING")])
async def test_a_symbol_that_is_not_trading_is_refused_and_its_status_logged(
    binance_client: BinanceClient, caplog: pytest.LogCaptureFixture, symbol: str, market: Market, status: str
) -> None:
    with pytest.raises(AppError) as raised:
        await binance_client.check_symbol_is_trading(symbol, market)

    assert raised.value.error_code is MarketDataError.SYMBOL_NOT_TRADING
    assert symbol in caplog.text
    assert status in caplog.text


@pytest.mark.parametrize(
    ("market", "address"),
    [(Market.SPOT, "https://api.binance.com/api/v3/klines"), (Market.PERP, "https://fapi.binance.com/fapi/v1/klines")],
)
async def test_candles_are_asked_from_the_right_market_and_symbol(
    binance_client: BinanceClient, fake_binance: FakeBinance, market: Market, address: str
) -> None:
    await binance_client.fetch_finished_candles_from("ETHUSDT", market, NEWEST_OPEN_TIME)

    request = fake_binance.candle_requests()[0]
    assert str(request.url).split("?")[0] == address
    assert request.url.params["symbol"] == "ETHUSDT"


async def test_one_callers_slow_down_holds_for_everyone(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    request_times: list[float] = []
    fake_binance.before_answering = lambda _request: request_times.append(fake_clock.now)
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"})]

    async with anyio.create_task_group() as task_group:
        for _ in range(3):
            task_group.start_soon(_send_one_request, binance_client)

    first_request_time, *later_request_times = request_times
    assert len(later_request_times) == 3
    assert min(later_request_times) >= first_request_time + 7


async def test_requests_are_a_quarter_second_apart(binance_client: BinanceClient, fake_clock: FakeClock) -> None:
    for _ in range(3):
        await _send_one_request(binance_client)

    assert fake_clock.sleeps == [0.25, 0.25]


@pytest.mark.parametrize(
    ("answer", "wait_seconds"),
    [
        (httpx2.Response(429, headers={"Retry-After": "120"}), 120),
        (httpx2.Response(418, headers={"Retry-After": "7"}), 7),
        (httpx2.Response(429), 60),
        (httpx2.Response(429, headers={"Retry-After": "0"}), 0.25),
    ],
    ids=["429", "418", "not told how long", "told not to wait"],
)
async def test_told_to_slow_down_it_waits_and_asks_again(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock, answer: httpx2.Response, wait_seconds: float
) -> None:
    fake_binance.failures = [answer]

    await _send_one_request(binance_client)

    assert fake_clock.sleeps == [wait_seconds]


async def test_told_to_wait_too_long_it_stops_and_says_how_long(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(418, headers={"Retry-After": "121"})]

    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert raised.value.retry_after_seconds == 121
    assert len(fake_binance.requests) == 1


async def test_during_a_pause_that_is_too_long_later_callers_stop_without_asking(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    fake_binance.failures = [httpx2.Response(418, headers={"Retry-After": "300"})]
    with pytest.raises(AppError):
        await _send_one_request(binance_client)

    fake_clock.now += 100
    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)
    assert raised.value.retry_after_seconds == 200
    assert len(fake_binance.requests) == 1

    fake_clock.now += 100
    await _send_one_request(binance_client)


async def test_told_to_slow_down_again_and_again_it_gives_up(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"}) for _ in range(10)]

    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)

    assert raised.value.retry_after_seconds == 7
    assert len(fake_binance.requests) == 6


async def test_after_giving_up_later_callers_still_wait_out_the_pause(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"}) for _ in range(6)]
    with pytest.raises(AppError):
        await _send_one_request(binance_client)
    fake_clock.sleeps.clear()

    await _send_one_request(binance_client)

    assert fake_clock.sleeps == [7]


@pytest.mark.parametrize(
    "failure",
    [
        httpx2.Response(503),
        httpx2.Response(408),
        httpx2.ReadTimeout("slow"),
        httpx2.ConnectError("refused"),
        httpx2.DecodingError("broken gzip"),
    ],
    ids=repr,
)
async def test_a_passing_failure_is_tried_again(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock, failure: httpx2.Response | httpx2.RequestError
) -> None:
    fake_binance.failures = [failure, failure]

    await _send_one_request(binance_client)

    assert fake_clock.sleeps == [1, 2]


async def test_a_lasting_failure_is_given_up_after_5_retries(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    fake_binance.failures = [httpx2.ReadTimeout("slow") for _ in range(10)]

    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert fake_clock.sleeps == [1, 2, 4, 8, 16]


@pytest.mark.parametrize(
    ("answer", "event"),
    [
        (httpx2.Response(400, json={"code": -1100, "msg": "Illegal characters"}), "binance_request_refused"),
        (httpx2.Response(403, text="<html>Forbidden</html>"), "binance_request_refused"),
        (httpx2.Response(200, text="<html>Maintenance</html>"), "binance_answer_unreadable"),
        (httpx2.Response(200, json=[[1679667540000, 1.5, 1.5, 1.5, 1.5, 1.5, 0, "0", 0, "0", "0", "0"]]), "binance_answer_unreadable"),
        (httpx2.Response(200, json=[[1679667540000, "1", "NaN", "1", "1", "1", 0, "0", 0, "0", "0", "0"]]), "binance_answer_unreadable"),
    ],
    ids=["refused request", "refused by a firewall", "not JSON", "prices as numbers", "price that is no number"],
)
async def test_an_answer_that_makes_no_sense_stops_at_once_and_is_logged(
    binance_client: BinanceClient, fake_binance: FakeBinance, caplog: pytest.LogCaptureFixture, answer: httpx2.Response, event: str
) -> None:
    fake_binance.failures = [answer]

    with pytest.raises(AppError) as raised:
        await _fetch_candles(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert len(fake_binance.requests) == 1
    assert event in caplog.text


async def _fetch_candles(binance_client: BinanceClient) -> list[MinuteCandle]:
    return await binance_client.fetch_finished_candles_from("BTCUSDT", Market.SPOT, UNIX_EPOCH)


async def _send_one_request(binance_client: BinanceClient) -> None:
    """The simplest call. Candles can take up to three requests."""
    await binance_client.check_symbol_is_trading("BTCUSDT", Market.SPOT)
