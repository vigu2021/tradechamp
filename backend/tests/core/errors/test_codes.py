import importlib
from pathlib import Path
from typing import Final

import pytest

from app.core.errors.codes import CoreError, ErrorCode, all_error_codes

APP_FOLDER: Final = Path(__file__).parents[3] / "app"
FEATURE_ERROR_MODULES: Final = {f"app.{errors_file.parent.name}.errors" for errors_file in APP_FOLDER.glob("*/errors.py")}


def test_error_codes_are_unique_across_features() -> None:
    codes = all_error_codes()

    assert len(codes) == len(set(codes))


def test_every_feature_s_codes_are_found() -> None:
    error_modules = [importlib.import_module(module_name) for module_name in FEATURE_ERROR_MODULES]
    error_enums = [
        CoreError,
        *(member for module in error_modules for member in vars(module).values() if _is_a_features_error_enum(member)),
    ]

    assert len(error_enums) > len(error_modules)
    for error_enum in error_enums:
        assert {member.code for member in error_enum} <= set(all_error_codes())


def test_every_feature_s_errors_module_is_imported_by_convention(monkeypatch: pytest.MonkeyPatch) -> None:
    imported_modules: list[str] = []
    monkeypatch.setattr(importlib, "import_module", imported_modules.append)

    all_error_codes()

    assert set(imported_modules) == FEATURE_ERROR_MODULES


def _is_a_features_error_enum(member: object) -> bool:
    return isinstance(member, type) and issubclass(member, ErrorCode) and member is not ErrorCode
