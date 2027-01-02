from collections.abc import Sequence
from typing import Final, override

import pytest

from app.chart.service import LiveChart
from app.chart.types import CoinListUpdated, StillConnected
from app.core.channel_listener import ChannelWatch
from app.instruments.types import COINS_CHANGED_CHANNEL, InstrumentSummary
from tests.support.fake_clock import FakeClock

pytestmark = pytest.mark.anyio

START: Final = FakeClock().now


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


async def _read_no_coins() -> Sequence[InstrumentSummary]:
    return []
