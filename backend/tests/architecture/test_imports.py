from typing import Final

import pytest

from tests.architecture.broken_rules import broken_rules

IMPORTS_OF_ANOTHER_FEATURES_CRUD: Final = [
    ("import app.users.crud", "may import"),
    ("import app.users.crud as users_crud", "may import"),
    ("from app.users import crud", "may import"),
    ("from app.users import crud as users_crud", "may import"),
    ("from app.users.crud import select_user_by_id", "may import"),
    ("from app.users.crud import *", "may import"),
    ("from app.users import *", "may import"),
    ("from app import users", "may import"),
    ("import app.users", "may import"),
    ("import app", "may import"),
    ("from ..users import crud", "a relative import"),
    ("from ..users.crud import select_user_by_id", "a relative import"),
    ("from app.users.service import crud", "may import"),
    ("from app.users import service\nservice.crud.select_user_by_id", "reaches a crud.py through another module"),
    ("import importlib\nimportlib.import_module('app.users.crud')", "importlib hides what is imported"),
    ("from importlib import import_module", "importlib hides what is imported"),
    ("__import__('app.users.crud')", "__import__ hides what is imported"),
    ("def load() -> None:\n    from app.users import crud", "may import"),
]


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "from app.users.router import router", "may import"),
        ("app/signals/service.py", "from app.cli.command import fail", "may import"),
        ("app/cli/backfill.py", "from app.market_data.binance.client import BinanceClient", "may import"),
        ("app/core/db.py", "from app.users.models import User", "may import"),
        ("app/main.py", "from app.users import crud", "may import"),
        ("app/signals/service.py", "from app.main import build_api", "may import"),
        ("app/signals/crud.py", "from app.users.models import User", "may import"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from app.signals import crud\ncrud.select_signals"),
        ("app/signals/service.py", "from app.users.service import find_user_by_id"),
        ("app/signals/router.py", "from app.auth.dependencies import CurrentUser"),
        ("app/signals/service.py", "import app.signals.crud\napp.signals.crud.select_signals"),
        ("app/signals/service.py", "from importlib.resources import files"),
        ("app/cli/export.py", "from app.main import build_api"),
        ("app/cli/backfill.py", "from app.market_data.jobs import backfill_candles"),
        ("app/signals/service.py", "from app.market_data.types import MinuteCandle"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []


@pytest.mark.parametrize(("source", "expected_problem"), IMPORTS_OF_ANOTHER_FEATURES_CRUD)
def test_every_way_to_import_another_features_crud_is_caught(source: str, expected_problem: str) -> None:
    problems = broken_rules("app/signals/service.py", source)

    assert len(problems) == 1
    assert expected_problem in problems[0]
