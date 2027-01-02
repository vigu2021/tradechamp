from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final, override

import pytest

from app.chart.service import LiveChart
from app.chart.types import CoinListUpdated, PriceFeedStopped, PriceUpdated, StillConnected
from app.core.channel_listener import ChannelWatch
from app.core.time import to_utc
from app.instruments.live_minutes import RecentMinutes
from app.instruments.models import LoadProblem, Market
from app.instruments.service import live_price_channel
from app.instruments.types import COINS_CHANGED_CHANNEL, InstrumentSummary, LiveMinute
from tests.support.fake_clock import FakeClock

pytestmark = pytest.mark.anyio

START: Final = FakeClock().now
MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))
BITCOIN: Final = InstrumentSummary(
    id=5,
    symbol="BTCUSDT",
    base_asset="BTC",
    quote_asset="USDT",
    market=Market.PERP,
    is_ready=True,
    load_problem=None,
    oldest_open_time=MIDNIGHT,
    newest_open_time=MIDNIGHT,
    last_price=Decimal(1),
    price_24h_ago=None,
)
ETHER: Final = replace(BITCOIN, id=7, symbol="ETHUSDT", base_asset="ETH")


class ScriptedWatch(ChannelWatch):
    """Messages arrive at fixed times of the fake clock, and waiting only moves that clock."""

    def __init__(self, clock: FakeClock) -> None:
        super().__init__()
        self._clock = clock
        self._arrivals: list[tuple[float, str, str]] = []

    def will_hear(self, channel: str, text: str = "", *, after_seconds: float) -> None:
        self._arrivals.append((START + after_seconds, channel, text))
        self._arrivals.sort()

    @override
    async def next_messages(self, *, max_wait_seconds: float) -> dict[str, str]:
        if self._has_news.is_set():
            return await super().next_messages(max_wait_seconds=0)

        wait_until = self._clock.now + max_wait_seconds
        if self._arrivals and self._arrivals[0][0] <= wait_until:
            arrives_at, channel, text = self._arrivals.pop(0)
            self._clock.now = max(self._clock.now, arrives_at)
            self.receive(channel, text)
        else:
            self._clock.now = wait_until
        return await super().next_messages(max_wait_seconds=0)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def channel_watch(clock: FakeClock) -> ScriptedWatch:
    return ScriptedWatch(clock)


@pytest.fixture
def live_chart(channel_watch: ScriptedWatch, clock: FakeClock) -> LiveChart:
    return LiveChart(channel_watch, _read_no_coins, current_time=clock.current_time)


async def test_the_coin_list_comes_first_and_at_once(live_chart: LiveChart, clock: FakeClock) -> None:
    assert await live_chart.next_event() == CoinListUpdated([])
    assert clock.now == START


async def test_several_changes_in_a_row_make_one_list(live_chart: LiveChart, channel_watch: ScriptedWatch, clock: FakeClock) -> None:
    await live_chart.next_event()
    for after_seconds in (2, 2.25, 2.5):
        channel_watch.will_hear(COINS_CHANGED_CHANNEL, after_seconds=after_seconds)

    assert await live_chart.next_event() == CoinListUpdated([])
    assert clock.now == START + 3
    assert await live_chart.next_event() == StillConnected()


async def test_a_change_during_the_read_leads_to_another_list(channel_watch: ScriptedWatch, clock: FakeClock) -> None:
    """The first read may have missed it."""

    async def read_while_something_changes() -> Sequence[InstrumentSummary]:
        if clock.now == START:
            channel_watch.receive(COINS_CHANGED_CHANNEL, "")
        return []

    live_chart = LiveChart(channel_watch, read_while_something_changes, current_time=clock.current_time)

    assert await live_chart.next_event() == CoinListUpdated([])
    assert await live_chart.next_event() == CoinListUpdated([])
    assert await live_chart.next_event() == StillConnected()


async def test_it_says_that_it_is_still_connected_after_three_quiet_seconds(live_chart: LiveChart, clock: FakeClock) -> None:
    await live_chart.next_event()

    for quiet_seconds in (3, 6):
        assert await live_chart.next_event() == StillConnected()
        assert clock.now == START + quiet_seconds


async def test_the_coin_list_can_be_sent_again_without_a_change(live_chart: LiveChart) -> None:
    await live_chart.next_event()

    live_chart.send_coin_list_again()

    assert await live_chart.next_event() == CoinListUpdated([])


async def test_prices_come_only_for_the_coin_last_asked_for(coin_chart: LiveChart, channel_watch: ScriptedWatch) -> None:
    await coin_chart.next_event()
    coin_chart.follow_price(BITCOIN.id)
    coin_chart.follow_price(ETHER.id)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("1"), after_seconds=0.5)
    channel_watch.will_hear(live_price_channel(ETHER), _price_message("2"), after_seconds=1)

    assert await coin_chart.next_event() == _price_event(ETHER, "2")

    coin_chart.follow_price(None)
    channel_watch.will_hear(live_price_channel(ETHER), _price_message("3"), after_seconds=1.5)
    assert await coin_chart.next_event() == StillConnected()


async def test_a_coin_asked_for_before_the_first_list_is_followed_too(coin_chart: LiveChart, channel_watch: ScriptedWatch) -> None:
    coin_chart.follow_price(BITCOIN.id)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("1"), after_seconds=1)

    assert await coin_chart.next_event() == CoinListUpdated([BITCOIN, ETHER])
    assert await coin_chart.next_event() == _price_event(BITCOIN, "1")


async def test_five_seconds_without_a_price_is_said_once_until_prices_come_again(
    coin_chart: LiveChart, channel_watch: ScriptedWatch, clock: FakeClock
) -> None:
    await coin_chart.next_event()
    coin_chart.follow_price(BITCOIN.id)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("1"), after_seconds=1)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("2"), after_seconds=10)

    events = [(await coin_chart.next_event(), clock.now - START) for _ in range(7)]

    assert events == [
        (_price_event(BITCOIN, "1"), 1),
        (StillConnected(), 4),
        (PriceFeedStopped(BITCOIN.id), 6),
        (StillConnected(), 9),
        (_price_event(BITCOIN, "2"), 10),
        (StillConnected(), 13),
        (PriceFeedStopped(BITCOIN.id), 15),
    ]


@pytest.mark.parametrize("has_stopped_trading", [True, False], ids=["stopped trading", "removed"])
async def test_a_coin_without_prices_stops_at_once(channel_watch: ScriptedWatch, clock: FakeClock, *, has_stopped_trading: bool) -> None:
    """Also if it only happens while the chart shows it, and prices can come again later."""
    later_bitcoin = [replace(BITCOIN, load_problem=LoadProblem.NOT_TRADING)] if has_stopped_trading else []
    coin_lists = iter([[BITCOIN], later_bitcoin, [BITCOIN]])

    async def read_next_list() -> Sequence[InstrumentSummary]:
        return next(coin_lists)

    live_chart = LiveChart(channel_watch, read_next_list, current_time=clock.current_time)
    await live_chart.next_event()
    live_chart.follow_price(BITCOIN.id)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("1"), after_seconds=1)
    assert await live_chart.next_event() == _price_event(BITCOIN, "1")

    live_chart.send_coin_list_again()
    assert await live_chart.next_event() == CoinListUpdated(later_bitcoin)
    assert await live_chart.next_event() == PriceFeedStopped(BITCOIN.id)
    assert clock.now == START + 1

    live_chart.send_coin_list_again()
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("2"), after_seconds=2)
    assert await live_chart.next_event() == CoinListUpdated([BITCOIN])
    assert await live_chart.next_event() == _price_event(BITCOIN, "2")


async def test_a_price_that_comes_together_with_the_removal_is_dropped(channel_watch: ScriptedWatch, clock: FakeClock) -> None:
    coin_lists = iter([[BITCOIN], []])

    async def read_next_list() -> Sequence[InstrumentSummary]:
        return next(coin_lists)

    live_chart = LiveChart(channel_watch, read_next_list, current_time=clock.current_time)
    await live_chart.next_event()
    live_chart.follow_price(BITCOIN.id)
    channel_watch.will_hear(COINS_CHANGED_CHANNEL, after_seconds=1)
    channel_watch.will_hear(live_price_channel(BITCOIN), _price_message("1"), after_seconds=2)

    assert await live_chart.next_event() == CoinListUpdated([])
    assert await live_chart.next_event() == PriceFeedStopped(BITCOIN.id)
    assert await live_chart.next_event() == StillConnected()


@pytest.fixture
def coin_chart(channel_watch: ScriptedWatch, clock: FakeClock) -> LiveChart:
    """Its list has two coins."""

    async def read_coins() -> Sequence[InstrumentSummary]:
        return [BITCOIN, ETHER]

    return LiveChart(channel_watch, read_coins, current_time=clock.current_time)


def _price_message(close: str) -> str:
    recent_minutes = RecentMinutes()
    recent_minutes.add([_minute(close)])
    return recent_minutes.to_message()


def _price_event(instrument: InstrumentSummary, close: str) -> PriceUpdated:
    return PriceUpdated(instrument.id, [_minute(close)])


def _minute(close: str) -> LiveMinute:
    price = Decimal(close)
    return LiveMinute(open_time=MIDNIGHT, open=price, high=price, low=price, close=price, volume=Decimal(1), trade_count=1)


async def _read_no_coins() -> Sequence[InstrumentSummary]:
    return []
