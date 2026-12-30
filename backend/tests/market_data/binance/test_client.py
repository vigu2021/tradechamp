from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from typing import Final

import anyio
import httpx2
import pytest

from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, to_utc
from app.market_data.binance.client import BinanceClient
from app.market_data.errors import MarketDataError
from app.market_data.models import Market
from app.market_data.types import MinuteCandle, TradingPair
from tests.market_data.fake_clock import FakeClock
from tests.support.fake_binance import FakeBinance, milliseconds, recorded_rows

pytestmark = pytest.mark.anyio

NEWEST_OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 19, tzinfo=UTC))
NEWEST_END: Final = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))


async def test_a_candle_keeps_every_decimal(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.rows = recorded_rows("pepeusdt_spot_first_minutes.json")
    # Too long for a float, which the recorded values are not.
    fake_binance.rows[0][5] = "123456789012.12345678"
    fake_binance.now = to_utc(datetime(2023, 5, 5, 19, tzinfo=UTC))

    candles = await binance_client.fetch_candles("PEPEUSDT", start=UNIX_EPOCH, end=fake_binance.now)

    assert candles[0] == MinuteCandle(
        open_time=to_utc(datetime(2023, 5, 5, 18, 0, tzinfo=UTC)),
        open=Decimal("0.00000197"),
        high=Decimal("0.00000439"),
        low=Decimal("0.00000197"),
        close=Decimal("0.00000328"),
        volume=Decimal("123456789012.12345678"),
    )


@pytest.mark.parametrize(
    ("seconds_since_end", "is_finished"),
    [(-30, False), (2, False), (59.999, False), (60, True)],
    ids=["running", "2 s", "59.999 s", "60 s"],
)
async def test_a_candle_counts_as_finished_60_seconds_after_its_end(
    binance_client: BinanceClient, fake_binance: FakeBinance, seconds_since_end: float, is_finished: bool
) -> None:
    fake_binance.now = NEWEST_END + timedelta(seconds=seconds_since_end)

    last_finished_open_time = await binance_client.fetch_last_finished_open_time()

    assert (last_finished_open_time >= NEWEST_OPEN_TIME) is is_finished


async def test_the_last_finished_candle_opened_at_a_whole_minute(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    fake_binance.now = NEWEST_END + timedelta(seconds=95, milliseconds=500)

    assert await binance_client.fetch_last_finished_open_time() == NEWEST_OPEN_TIME


async def test_a_page_holds_the_candles_from_its_start_to_its_end(binance_client: BinanceClient) -> None:
    start = NEWEST_OPEN_TIME - timedelta(minutes=2)

    candles = await binance_client.fetch_candles("BTCUSDT", start=start, end=NEWEST_OPEN_TIME - timedelta(minutes=1))

    assert [candle.open_time for candle in candles] == [start, NEWEST_OPEN_TIME - timedelta(minutes=1)]


@pytest.mark.parametrize("minutes_off", [-1, 2], ids=["before the start", "after the end"])
async def test_a_page_with_a_candle_outside_its_range_is_refused(
    binance_client: BinanceClient, fake_binance: FakeBinance, caplog: pytest.LogCaptureFixture, minutes_off: int
) -> None:
    start = NEWEST_OPEN_TIME - timedelta(minutes=1)
    [good_row, wrong_row] = fake_binance.rows[-2:]
    wrong_open_time = milliseconds(start + timedelta(minutes=minutes_off))
    fake_binance.failures = [httpx2.Response(200, json=[good_row, [wrong_open_time, *wrong_row[1:]]])]

    with pytest.raises(AppError) as raised:
        await binance_client.fetch_candles("BTCUSDT", start=start, end=NEWEST_OPEN_TIME)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert "binance_candles_out_of_range" in caplog.text


@pytest.mark.parametrize(
    ("market", "symbols"), [(Market.SPOT, ["BTCUSDT", "PEPEUSDT"]), (Market.PERP, ["BTCUSDT", "TSLAUSDT"])], ids=["spot", "perp"]
)
async def test_the_trading_pairs_leave_out_stopped_symbols_and_dated_futures(
    binance_http_client: httpx2.AsyncClient, market: Market, symbols: list[str]
) -> None:
    """The recorded lists also have BTTUSDT, FTTUSDT (both stopped) and BTCUSDT_270326."""
    trading_pairs = await BinanceClient(binance_http_client, market).fetch_trading_pairs()

    assert trading_pairs == [
        TradingPair(symbol=symbol, base_asset=symbol.removesuffix("USDT"), quote_asset="USDT", market=market) for symbol in symbols
    ]


@pytest.mark.parametrize(
    ("market", "address"),
    [(Market.SPOT, "https://api.binance.com/api/v3/klines"), (Market.PERP, "https://fapi.binance.com/fapi/v1/klines")],
)
async def test_candles_are_asked_from_the_right_market_and_symbol(
    binance_http_client: httpx2.AsyncClient, fake_binance: FakeBinance, market: Market, address: str
) -> None:
    await BinanceClient(binance_http_client, market).fetch_candles("ETHUSDT", start=UNIX_EPOCH, end=NEWEST_OPEN_TIME)

    [request] = fake_binance.requests
    assert str(request.url).split("?")[0] == address
    assert request.url.params["symbol"] == "ETHUSDT"


async def test_a_slow_answer_does_not_hold_up_other_requests(binance_client: BinanceClient, fake_binance: FakeBinance) -> None:
    other_was_answered = anyio.Event()

    async def hold_back_the_candles(request: httpx2.Request) -> None:
        if request.url.path.endswith("/klines"):
            await other_was_answered.wait()

    fake_binance.before_answering = hold_back_the_candles

    with anyio.fail_after(1):
        async with anyio.create_task_group() as task_group:
            task_group.start_soon(partial(binance_client.fetch_candles, "BTCUSDT", start=UNIX_EPOCH, end=NEWEST_OPEN_TIME))
            await anyio.wait_all_tasks_blocked()
            await _send_one_request(binance_client)
            other_was_answered.set()


async def test_one_callers_slow_down_holds_for_everyone_on_its_market(
    binance_http_client: httpx2.AsyncClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    spot_client = BinanceClient(binance_http_client, Market.SPOT)
    perp_client = BinanceClient(binance_http_client, Market.PERP)
    request_times: list[tuple[str, float]] = []
    fake_binance.before_answering = lambda request: request_times.append((request.url.host, fake_clock.now))
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"})]
    told_to_wait_at = fake_clock.now

    with pytest.raises(AppError):
        await _send_one_request(spot_client)
    await _send_one_request(perp_client)
    async with anyio.create_task_group() as task_group:
        for _ in range(3):
            task_group.start_soon(_send_one_request, spot_client)

    _refused_request, perp_request, *later_spot_requests = request_times
    assert perp_request == ("fapi.binance.com", told_to_wait_at)
    assert len(later_spot_requests) == 3
    assert min(later_spot_requests) >= ("api.binance.com", told_to_wait_at + 7)


async def test_a_slow_down_reaches_a_caller_that_is_already_waiting(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    """The second one is waiting for its turn when the first one's answer comes."""
    request_times: list[float] = []
    fake_binance.before_answering = lambda _request: request_times.append(fake_clock.now)
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "7"})]

    async def send_the_refused_request() -> None:
        with pytest.raises(AppError):
            await _send_one_request(binance_client)

    async with anyio.create_task_group() as task_group:
        task_group.start_soon(send_the_refused_request)
        task_group.start_soon(_send_one_request, binance_client)

    first_request_time, second_request_time = request_times
    assert second_request_time >= first_request_time + 7


@pytest.mark.parametrize(("market", "seconds"), [(Market.SPOT, 0.1), (Market.PERP, 0.25)])
async def test_requests_are_spaced_out(
    binance_http_client: httpx2.AsyncClient, fake_clock: FakeClock, market: Market, seconds: float
) -> None:
    binance_client = BinanceClient(binance_http_client, market)

    for _ in range(3):
        await _send_one_request(binance_client)

    assert fake_clock.sleeps == pytest.approx([seconds, seconds])


@pytest.mark.parametrize(
    ("answer", "told_seconds"),
    [
        (httpx2.Response(429, headers={"Retry-After": "120"}), 120),
        (httpx2.Response(418, headers={"Retry-After": "7"}), 7),
        (httpx2.Response(429), 60),
    ],
    ids=["429", "418", "not told how long"],
)
async def test_told_to_slow_down_it_says_how_long_and_the_next_request_waits(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock, answer: httpx2.Response, told_seconds: int
) -> None:
    fake_binance.failures = [answer]
    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)
    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert raised.value.retry_after_seconds == told_seconds

    await _send_one_request(binance_client)

    assert fake_clock.sleeps == [told_seconds]


async def test_told_not_to_wait_it_still_spaces_out_its_requests(
    binance_client: BinanceClient, fake_binance: FakeBinance, fake_clock: FakeClock
) -> None:
    fake_binance.failures = [httpx2.Response(429, headers={"Retry-After": "0"})]
    with pytest.raises(AppError):
        await _send_one_request(binance_client)

    await _send_one_request(binance_client)

    assert fake_clock.sleeps == pytest.approx([0.1])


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
async def test_a_failure_is_raised_without_trying_again(
    binance_client: BinanceClient, fake_binance: FakeBinance, failure: httpx2.Response | httpx2.RequestError
) -> None:
    fake_binance.failures = [failure]

    with pytest.raises(AppError) as raised:
        await _send_one_request(binance_client)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert raised.value.retry_after_seconds is None
    assert len(fake_binance.requests) == 1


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
        await binance_client.fetch_candles("BTCUSDT", start=UNIX_EPOCH, end=NEWEST_OPEN_TIME)

    assert raised.value.error_code is MarketDataError.EXCHANGE_UNAVAILABLE
    assert len(fake_binance.requests) == 1
    assert event in caplog.text


async def _send_one_request(binance_client: BinanceClient) -> None:
    """Any call does: they all wait and fail in the same way."""
    await binance_client.fetch_last_finished_open_time()
