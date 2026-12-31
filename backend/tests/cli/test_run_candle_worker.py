"""`tradechamp run-candle-worker`, run through `main`. These tests are not async: `main` starts its own event loop."""

import pytest

from app.cli.command import EXIT_INTERRUPTED
from app.cli.main import main
from app.instruments.jobs import CandleWorker
from tests.support.helpers import make_test_settings


def test_the_worker_runs_until_ctrl_c(monkeypatch: pytest.MonkeyPatch) -> None:
    """What it does is tested in `tests/instruments/test_jobs.py`."""

    async def press_ctrl_c(_worker: CandleWorker) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("app.cli.run_candle_worker.get_settings", make_test_settings)
    monkeypatch.setattr(CandleWorker, "run", press_ctrl_c)

    assert main(["run-candle-worker"]) == EXIT_INTERRUPTED
