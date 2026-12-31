"""`tradechamp run-candle-worker`, run through `main`. These tests are not async: `main` starts its own event loop."""

import pytest

from app.cli.command import EXIT_INTERRUPTED
from app.cli.main import main
from app.core.valkey import VALKEY_TIMEOUT_SECONDS
from app.market_data.jobs import CandleWorker
from app.market_data.worker_signals import MAX_WAIT_SECONDS
from tests.support.helpers import make_test_settings


def test_the_worker_runs_until_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    """What it does is tested in `tests/market_data/test_jobs.py`."""
    read_timeouts: list[float] = []

    async def look_and_press_ctrl_c(worker: CandleWorker) -> None:
        clients = (worker._valkey_client, worker._waiting_valkey_client)
        read_timeouts.extend(client.connection_pool.connection_kwargs["socket_timeout"] for client in clients)
        raise KeyboardInterrupt

    monkeypatch.setattr("app.cli.run_candle_worker.get_settings", make_test_settings)
    monkeypatch.setattr(CandleWorker, "run", look_and_press_ctrl_c)

    assert main(["run-candle-worker"]) == EXIT_INTERRUPTED
    usual_timeout, waiting_timeout = read_timeouts
    assert usual_timeout == VALKEY_TIMEOUT_SECONDS
    assert waiting_timeout > MAX_WAIT_SECONDS
