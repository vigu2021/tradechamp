from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Final

import anyio
import pytest

from app.core.errors.codes import AppError
from app.core.time import to_utc
from app.instruments.binance.stream import MinuteStream, open_minute_stream
from app.instruments.errors import InstrumentError
from app.instruments.models import Market
from app.instruments.types import LiveMinute
from tests.instruments.fake_binance_stream import FakeBinanceStream, minute_message

pytestmark = pytest.mark.anyio

OPEN_TIME: Final = to_utc(datetime(2023, 3, 24, 14, 20, tzinfo=UTC))


async def test_a_message_becomes_a_minute(fake_stream: FakeBinanceStream) -> None:
    async with open_minute_stream(Market.PERP) as minute_stream:
        await _follow(minute_stream, {"BTCUSDT"})
        await fake_stream.send_minute("BTCUSDT", OPEN_TIME, trade_count=2078, close="27000.50")

        symbol, minute = await minute_stream.read()

    assert symbol == "BTCUSDT"
    assert minute == LiveMinute(
        open_time=OPEN_TIME,
        open=Decimal(26990),
        high=Decimal(27100),
        low=Decimal(26900),
        close=Decimal("27000.50"),
        volume=Decimal("73.746"),
        trade_count=2078,
    )


@pytest.mark.parametrize(
    "text",
    [
        '{"error":{"code":2,"msg":"Invalid request"},"id":1}',
        minute_message("BTCUSDT", OPEN_TIME, interval="5m"),
        minute_message("BTCUSDT", OPEN_TIME).replace('"27000.00"', "27000.00"),
        "not JSON",
    ],
    ids=["refusal", "another timeframe", "price as a number", "not JSON"],
)
async def test_another_format_is_refused(fake_stream: FakeBinanceStream, text: str) -> None:
    async with open_minute_stream(Market.PERP) as minute_stream:
        await _follow(minute_stream, {"BTCUSDT"})
        await fake_stream.send_text(text)

        with _raises_exchange_unavailable():
            await minute_stream.read()


async def test_coins_are_added_and_removed_on_the_same_connection(fake_stream: FakeBinanceStream) -> None:
    async with open_minute_stream(Market.PERP) as minute_stream:
        for symbols in ({"BTCUSDT", "ETHUSDT"}, {"ETHUSDT", "SOLUSDT"}, {"ETHUSDT", "SOLUSDT"}):
            await _follow(minute_stream, symbols)

    assert [(request["method"], request["params"]) for request in fake_stream.requests] == [
        ("SUBSCRIBE", ["btcusdt@kline_1m", "ethusdt@kline_1m"]),
        ("UNSUBSCRIBE", ["btcusdt@kline_1m"]),
        ("SUBSCRIBE", ["solusdt@kline_1m"]),
    ]
    assert fake_stream.connection_count == 1


async def test_following_without_a_confirmation_fails(fake_stream: FakeBinanceStream, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.instruments.binance.stream.CONFIRMATION_TIMEOUT_SECONDS", 0.05)
    fake_stream.is_confirming = False

    async with open_minute_stream(Market.PERP) as minute_stream:
        with _raises_exchange_unavailable():
            await minute_stream.follow(frozenset({"BTCUSDT"}))


async def test_a_cut_connection_fails(fake_stream: FakeBinanceStream) -> None:
    async with open_minute_stream(Market.PERP) as minute_stream:
        await _follow(minute_stream, {"BTCUSDT"})
        await fake_stream.cut_connection()

        with _raises_exchange_unavailable():
            await minute_stream.read()
        with _raises_exchange_unavailable():
            await minute_stream.follow(frozenset({"ETHUSDT"}))


@pytest.mark.parametrize(
    ("status", "headers", "wait_seconds"),
    [
        (HTTPStatus.TOO_MANY_REQUESTS, {"Retry-After": "7"}, 7),
        (HTTPStatus.IM_A_TEAPOT, {}, 60),
        (HTTPStatus.SERVICE_UNAVAILABLE, {"Retry-After": "7"}, None),
    ],
    ids=["slow down, with a time", "banned, without a time", "another refusal"],
)
async def test_a_refused_connection_says_how_long_to_wait(
    fake_stream: FakeBinanceStream, status: HTTPStatus, headers: dict[str, str], wait_seconds: int | None
) -> None:
    fake_stream.refusals = [(status, headers)]

    with pytest.raises(AppError) as raised:
        async with open_minute_stream(Market.PERP):
            pass

    assert raised.value.error_code is InstrumentError.EXCHANGE_UNAVAILABLE
    assert raised.value.retry_after_seconds == wait_seconds


async def _follow(minute_stream: MinuteStream, symbols: set[str]) -> None:
    """Reads the confirmation meanwhile, as `PriceFeed` does."""
    async with _reading(minute_stream):
        await minute_stream.follow(frozenset(symbols))


@asynccontextmanager
async def _reading(minute_stream: MinuteStream) -> AsyncGenerator[None]:
    async with anyio.create_task_group() as task_group:
        task_group.start_soon(minute_stream.read)
        yield
        task_group.cancel_scope.cancel()


def _raises_exchange_unavailable() -> pytest.RaisesExc[AppError]:
    return pytest.raises(AppError, match=InstrumentError.EXCHANGE_UNAVAILABLE.code)
