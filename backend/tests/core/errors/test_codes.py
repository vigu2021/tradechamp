import importlib
from pathlib import Path

import app
from app.core.errors.codes import ErrorCode


def test_error_codes_are_unique_across_features() -> None:
    _import_every_feature_errors_module()

    codes = [member.code for feature_errors in ErrorCode.__subclasses__() for member in feature_errors.__members__.values()]

    assert len(codes) == len(set(codes))


def _import_every_feature_errors_module() -> None:
    """Import each `app/<feature>/errors.py`, so features no test touched are checked too."""
    app_folder = Path(app.__path__[0])
    for errors_file in app_folder.glob("*/errors.py"):
        importlib.import_module(f"app.{errors_file.parent.name}.errors")
