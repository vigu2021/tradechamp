"""`tradechamp run-candle-worker`, run through `main`. These tests are not async: `main` starts its own event loop."""

import anyio
import pytest

from app.cli.command import EXIT_INTERRUPTED
from app.cli.main import main
from app.instruments.jobs import CandleWorker, PriceFeed
from tests.support.helpers import make_test_settings


def test_the_worker_and_the_price_feed_run_until_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    """What they do is tested in `tests/instruments/`."""
    is_feed_running = anyio.Event()

    async def press_ctrl_c_once_both_run(_worker: CandleWorker) -> None:
        await is_feed_running.wait()
        raise KeyboardInterrupt

    async def run_feed(_price_feed: PriceFeed) -> None:
        is_feed_running.set()
        await anyio.sleep_forever()

    monkeypatch.setattr("app.cli.run_candle_worker.get_settings", make_test_settings)
    monkeypatch.setattr(CandleWorker, "run", press_ctrl_c_once_both_run)
    monkeypatch.setattr(PriceFeed, "run", run_feed)

    assert main(["run-candle-worker"]) == EXIT_INTERRUPTED
