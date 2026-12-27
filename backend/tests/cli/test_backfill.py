"""`tradechamp backfill`, run through `main` against a stand-in for Binance.

These tests are not async: `main` starts its own event loop. They commit for real, so those that save something delete it
before and after.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace

import anyio
import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.exc import ProgrammingError

from app.cli.command import EXIT_BAD_INPUT, EXIT_FAILED, EXIT_INTERRUPTED, EXIT_OK
from app.cli.main import main
from app.core.config import Settings
from app.core.db import create_database_engine
from app.core.time import to_utc
from app.market_data.models import Candle, Instrument
from tests.support.fake_binance import FakeBinance, milliseconds, recorded_rows
from tests.support.helpers import UNREACHABLE_DATABASE_URL, make_test_settings


@pytest.fixture
def cli_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    test_settings = make_test_settings()
    monkeypatch.setattr("app.cli.backfill.get_settings", lambda: test_settings)
    return test_settings


@pytest.fixture
def fake_binance(monkeypatch: pytest.MonkeyPatch) -> FakeBinance:
    """PEPEUSDT on spot, 5 minutes and a bit after it was listed at 18:00: all 5 candles are finished."""
    binance = FakeBinance(rows=recorded_rows("pepeusdt_spot_first_minutes.json"), now=to_utc(datetime(2023, 5, 5, 18, 6, tzinfo=UTC)))
    http_client = binance.open_http_client()
    monkeypatch.setattr("app.cli.backfill.httpx2.AsyncClient", lambda: http_client)
    monkeypatch.setattr("app.market_data.binance.client.SECONDS_BETWEEN_REQUESTS", 0)
    # Or the recorded candles would one day be older than 5 years.
    monkeypatch.setattr("app.cli.backfill.datetime", SimpleNamespace(now=lambda _time_zone: binance.now))
    return binance


@pytest.fixture
def no_saved_candles(migrated_test_database_url: SecretStr) -> Iterator[None]:
    anyio.run(_delete_every_candle, migrated_test_database_url)
    yield
    anyio.run(_delete_every_candle, migrated_test_database_url)


@pytest.mark.usefixtures("cli_settings", "fake_binance", "no_saved_candles")
def test_backfill_loads_a_coin_and_shows_how_far_it_got(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["backfill", "pepeusdt", "spot"])

    saved = "Saved from 2023-05-05 18:00 to 2023-05-05 18:04 UTC."
    assert exit_code == EXIT_OK
    assert capsys.readouterr().out == f"{saved}\nDone. {saved}\n"


@pytest.mark.usefixtures("cli_settings", "no_saved_candles")
def test_backfill_starts_five_years_ago(fake_binance: FakeBinance, capsys: pytest.CaptureFixture[str]) -> None:
    """5 years before 18:06 on 5 May 2023, counted as 5 times 365 days, is 18:06 on 6 May 2018."""
    newest_row = fake_binance.rows[-1]
    older_open_times = [to_utc(datetime(2018, 5, 6, 18, minute, tzinfo=UTC)) for minute in (5, 6)]
    fake_binance.rows = [*([milliseconds(open_time), *newest_row[1:]] for open_time in older_open_times), newest_row]

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_OK
    assert capsys.readouterr().out.endswith("Done. Saved from 2018-05-06 18:06 to 2023-05-05 18:04 UTC.\n")


@pytest.mark.usefixtures("cli_settings", "no_saved_candles")
def test_backfill_says_when_there_is_nothing_to_save_yet(fake_binance: FakeBinance, capsys: pytest.CaptureFixture[str]) -> None:
    fake_binance.now = to_utc(datetime(2023, 5, 5, 18, 0, tzinfo=UTC))

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_OK
    assert capsys.readouterr().out == "Binance has no finished candles for it yet.\n"


@pytest.mark.usefixtures("cli_settings", "fake_binance", "no_saved_candles")
@pytest.mark.parametrize(
    ("symbol", "message"),
    [("NOPEUSDT", "Binance has no such symbol on this market."), ("bttusdt", "This symbol isn't trading on Binance right now.")],
    ids=["unknown", "not trading"],
)
def test_backfill_refuses_a_symbol(capsys: pytest.CaptureFixture[str], symbol: str, message: str) -> None:
    assert main(["backfill", symbol, "spot"]) == EXIT_FAILED
    assert capsys.readouterr().err.rstrip().endswith(message)


@pytest.mark.usefixtures("cli_settings")
def test_backfill_says_when_to_try_again(fake_binance: FakeBinance, capsys: pytest.CaptureFixture[str]) -> None:
    fake_binance.failures = [httpx2.Response(418, headers={"Retry-After": "300"})]

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_FAILED
    assert capsys.readouterr().err.rstrip().endswith("Binance refuses our requests for now. Try again in 300 seconds.")


@pytest.mark.usefixtures("cli_settings", "no_saved_candles")
@pytest.mark.parametrize(
    ("column", "impossible_value", "constraint_name"),
    [(2, "0.00000001", "candles_price_range_check"), (5, "-1.00", "candles_volume_range_check")],
    ids=["high below its close", "negative volume"],
)
def test_backfill_names_an_impossible_candle(
    fake_binance: FakeBinance, capsys: pytest.CaptureFixture[str], column: int, impossible_value: str, constraint_name: str
) -> None:
    fake_binance.rows[2][column] = impossible_value

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_FAILED
    message = capsys.readouterr().err
    assert "2023-05-05 18:02:00+00" in message
    assert constraint_name in message


@pytest.mark.usefixtures("cli_settings")
def test_backfill_stops_quietly_on_ctrl_c(fake_binance: FakeBinance) -> None:
    def press_ctrl_c(_request: httpx2.Request) -> None:
        raise KeyboardInterrupt

    fake_binance.before_answering = press_ctrl_c

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_INTERRUPTED


@pytest.mark.usefixtures("fake_binance")
def test_backfill_says_when_postgres_is_unreachable(
    cli_settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    unreachable_settings = cli_settings.model_copy(update={"database_url": UNREACHABLE_DATABASE_URL})
    monkeypatch.setattr("app.cli.backfill.get_settings", lambda: unreachable_settings)

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_FAILED
    assert capsys.readouterr().err.startswith("Couldn't reach Postgres")


@pytest.mark.usefixtures("cli_settings", "fake_binance")
def test_backfill_logs_any_other_database_error(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    async def fail_in_postgres(*_arguments: object, **_options: object) -> None:
        raise ProgrammingError(None, None, Exception("no such table"))

    monkeypatch.setattr("app.cli.backfill.backfill_candles", fail_in_postgres)

    assert main(["backfill", "PEPEUSDT", "spot"]) == EXIT_FAILED
    printed = capsys.readouterr()
    assert "Stopped because of a database error" in printed.err
    assert "backfill_failed" in printed.out + printed.err


def test_backfill_refuses_an_unknown_market() -> None:
    with pytest.raises(SystemExit) as exited:
        main(["backfill", "BTCUSDT", "futures"])

    assert exited.value.code == EXIT_BAD_INPUT


async def _delete_every_candle(database_url: SecretStr) -> None:
    """Of every coin, so a symbol that was wrongly accepted doesn't break other tests."""
    database_engine = create_database_engine(database_url)
    try:
        async with database_engine.begin() as connection:
            await connection.execute(delete(Candle))
            await connection.execute(delete(Instrument))
    finally:
        await database_engine.dispose()
