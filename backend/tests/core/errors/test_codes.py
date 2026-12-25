import importlib
from pathlib import Path
from typing import Final

import pytest

from app.auth.errors import AuthError
from app.core.errors.codes import CoreError, all_error_codes
from app.users.errors import UserError

APP_FOLDER: Final = Path(__file__).parents[3] / "app"
FEATURE_ERROR_MODULES: Final = {f"app.{errors_file.parent.name}.errors" for errors_file in APP_FOLDER.glob("*/errors.py")}


def test_error_codes_are_unique_across_features() -> None:
    codes = all_error_codes()

    assert len(codes) == len(set(codes))


def test_every_feature_s_codes_are_found() -> None:
    codes = set(all_error_codes())

    for error_enum in (CoreError, AuthError, UserError):
        assert {member.code for member in error_enum} <= codes


def test_every_feature_s_errors_module_is_imported_by_convention(monkeypatch: pytest.MonkeyPatch) -> None:
    imported_modules: list[str] = []
    monkeypatch.setattr(importlib, "import_module", imported_modules.append)

    all_error_codes()

    assert set(imported_modules) == FEATURE_ERROR_MODULES
