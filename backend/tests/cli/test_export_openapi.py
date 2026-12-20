"""`tradechamp export-openapi`, run through `main` with no settings in the environment, as on a fresh checkout."""

import json
from pathlib import Path
from typing import Final

import pytest

from app.cli.command import EXIT_FAILED, EXIT_OK
from app.cli.main import main
from app.core.config import Settings
from app.main import build_api

SETTINGS_ENV_VARS: Final = ("WEB_ORIGIN", "DATABASE_URL", "VALKEY_URL", "LOG_FORMAT", "SESSION_COOKIE_SECURE")


@pytest.fixture
def no_settings_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the settings from the environment and set an invalid log level, which reading the settings would refuse.

    The `TEST_`-prefixed values the `settings` fixture reads are left alone.
    """
    for env_var in SETTINGS_ENV_VARS:
        monkeypatch.delenv(env_var, raising=False)
    monkeypatch.setenv("LOG_LEVEL", "invalid")


@pytest.mark.usefixtures("no_settings_in_environment")
def test_export_openapi_writes_the_schema_here_without_any_settings(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_schema = build_api(settings).openapi()
    monkeypatch.chdir(tmp_path)

    assert main(["export-openapi"]) == EXIT_OK

    assert (tmp_path / "openapi.json").read_text(encoding="utf-8") == json.dumps(expected_schema, indent=2, sort_keys=True) + "\n"


@pytest.mark.usefixtures("no_settings_in_environment")
def test_export_openapi_writes_where_it_is_told(tmp_path: Path) -> None:
    output_path = tmp_path / "schema" / "api.json"
    output_path.parent.mkdir()

    assert main(["export-openapi", "--output", str(output_path)]) == EXIT_OK

    assert json.loads(output_path.read_text(encoding="utf-8"))["info"]["title"] == "Tradechamp"


@pytest.mark.usefixtures("no_settings_in_environment")
def test_export_openapi_says_when_it_cannot_write(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing_folder_path = tmp_path / "missing" / "openapi.json"

    assert main(["export-openapi", "--output", str(missing_folder_path)]) == EXIT_FAILED

    assert "Couldn't write" in capsys.readouterr().err
