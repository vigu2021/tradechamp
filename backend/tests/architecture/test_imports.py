from typing import Final

import pytest

from tests.architecture.broken_rules import broken_rules

IMPORTS_OF_ANOTHER_FEATURES_CRUD: Final = [
    "import app.users.crud",
    "import app.users.crud as users_crud",
    "from app.users import crud",
    "from app.users import crud as users_crud",
    "from app.users.crud import select_user_by_id",
    "from app.users.crud import *",
    "from app.users import *",
    "from app import users",
    "import app.users",
    "import app",
    "from ..users import crud",
    "from ..users.crud import select_user_by_id",
    "from app.users.service import crud",
    "from app.users import service\nservice.crud.select_user_by_id",
    "import importlib\nimportlib.import_module('app.users.crud')",
    "from importlib import import_module",
    "__import__('app.users.crud')",
    "def load() -> None:\n    from app.users import crud",
]


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from app.users.router import router"),
        ("app/signals/service.py", "from app.cli.command import fail"),
        ("app/core/db.py", "from app.users.models import User"),
        ("app/main.py", "from app.users import crud"),
        ("app/signals/service.py", "from app.main import build_api"),
        ("app/signals/crud.py", "from app.users.models import User"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from app.signals import crud\ncrud.select_signals"),
        ("app/signals/service.py", "from app.users.service import find_user_by_id"),
        ("app/signals/router.py", "from app.auth.dependencies import CurrentUser"),
        ("app/signals/service.py", "import app.signals.crud\napp.signals.crud.select_signals"),
        ("app/signals/service.py", "from importlib.resources import files"),
        ("app/cli/export.py", "from app.main import build_api"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []


@pytest.mark.parametrize("source", IMPORTS_OF_ANOTHER_FEATURES_CRUD)
def test_every_way_to_import_another_features_crud_is_caught(source: str) -> None:
    assert broken_rules("app/signals/service.py", source) != []
