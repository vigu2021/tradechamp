from datetime import UTC, datetime
from typing import Final

import pytest

from app.candles.types import MINUTE_LENGTH
from app.core.time import UtcDateTime, to_utc
from app.instruments.models import LoadProblem, Market
from app.instruments.service import _loaded_percent, _watch_status
from app.instruments.types import InstrumentSummary, WatchStatus

pytestmark = pytest.mark.anyio

MIDNIGHT: Final = to_utc(datetime(2026, 12, 1, tzinfo=UTC))


@pytest.mark.parametrize(
    ("load_problem", "is_ready", "newest_minutes_ago", "status"),
    [
        (LoadProblem.NOT_TRADING, True, 2, WatchStatus.NOT_TRADING),
        (LoadProblem.FAILED, False, None, WatchStatus.FAILED),
        (None, True, 5, WatchStatus.UP_TO_DATE),
        (None, True, 6, WatchStatus.BEHIND),
        (None, False, None, WatchStatus.WAITING),
        (None, False, 2, WatchStatus.LOADING),
    ],
)
def test_the_status_is_the_first_that_fits(
    load_problem: LoadProblem | None, is_ready: bool, newest_minutes_ago: int | None, status: WatchStatus
) -> None:
    newest_open_time = None if newest_minutes_ago is None else MIDNIGHT - newest_minutes_ago * MINUTE_LENGTH
    instrument = _summary(is_ready=is_ready, load_problem=load_problem, newest_open_time=newest_open_time)

    assert _watch_status(instrument, worker_is_running=True, now=MIDNIGHT) is status
    assert _watch_status(instrument, worker_is_running=False, now=MIDNIGHT) is WatchStatus.NOT_UPDATING


@pytest.mark.parametrize(
    ("oldest_minutes_ago", "newest_minutes_ago", "percent"),
    [(None, None, 0), (1000, 1000, 0), (1000, 601, 39), (1000, 600, 40), (1000, 2, 99), (100_000, 0, 99), (0, 0, 0)],
    ids=["no candles", "first candle", "rounds down", "exact", "nearly done", "never 100", "clock behind"],
)
def test_the_percentage_counts_from_its_first_candle_to_now(
    oldest_minutes_ago: int | None, newest_minutes_ago: int | None, percent: int
) -> None:
    oldest_open_time = None if oldest_minutes_ago is None else MIDNIGHT - oldest_minutes_ago * MINUTE_LENGTH
    newest_open_time = None if newest_minutes_ago is None else MIDNIGHT - newest_minutes_ago * MINUTE_LENGTH
    instrument = _summary(oldest_open_time=oldest_open_time, newest_open_time=newest_open_time)

    assert _loaded_percent(instrument, now=MIDNIGHT) == percent


def _summary(
    *,
    is_ready: bool = False,
    load_problem: LoadProblem | None = None,
    oldest_open_time: UtcDateTime | None = None,
    newest_open_time: UtcDateTime | None = None,
) -> InstrumentSummary:
    return InstrumentSummary(
        id=1,
        symbol="BTCUSDT",
        base_asset="BTC",
        quote_asset="USDT",
        market=Market.PERP,
        is_ready=is_ready,
        load_problem=load_problem,
        oldest_open_time=oldest_open_time,
        newest_open_time=newest_open_time,
        last_price=None,
        price_24h_ago=None,
    )
