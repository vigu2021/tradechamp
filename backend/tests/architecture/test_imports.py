from itertools import pairwise
from typing import Final

import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.code_files import APP_FILES, BACKEND_FOLDER
from tests.architecture.rules.imports import feature_circle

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
        ("app/cli/run_candle_worker.py", "from app.market_data.binance.client import BinanceClient", "may import"),
        ("app/core/db.py", "from app.users.models import User", "may import"),
        ("app/main.py", "from app.users import crud", "may import"),
        ("app/signals/service.py", "from app.main import build_api", "may import"),
        ("app/signals/router.py", "from app.signals import crud", "let the feature's service.py run the query"),
        ("app/signals/router.py", "from app.signals.service import crud", "let the feature's service.py run the query"),
        ("app/signals/router.py", "from app.signals import service\nservice.crud.select_signals", "reaches a crud.py"),
        ("app/signals/router.py", "from app.signals.jobs import scan_market", "let the CLI or a worker run the job"),
        ("app/signals/router.py", "from app.signals.indicators import moving_average", "may import"),
        ("app/signals/service.py", "from app.signals.dependencies import OwnedSignal", "let the route pass the value"),
        ("app/signals/service.py", "from app.signals.schemas import SignalResponse", "use the feature's types.py or models.py"),
        ("app/signals/crud.py", "from app.signals.service import find_signal", "may import"),
        ("app/signals/crud.py", "from app.users.service import find_user_by_id", "may import"),
        ("app/signals/engine/crud.py", "from app.signals.service import find_signal", "may import"),
        ("app/signals/indicators.py", "from app.signals.service import find_signal", "may import"),
        ("app/signals/models.py", "from app.signals.crud import select_signals", "let the feature's service.py run the query"),
        ("app/signals/service.py", "from app.auth.dependencies import CurrentUser", "let the route pass the value"),
        ("app/signals/service.py", "from app.market_data.jobs import CandleWorker", "let the CLI or a worker run the job"),
        ("app/signals/router.py", "from app.auth.schemas import UserResponse", "use the feature's types.py or models.py"),
        ("app/signals/service.py", "from app.users.service import *", "may import"),
        ("app/signals/service.py", "from app.signals.crud import *", "may import"),
        ("app/signals/service.py", "from app.auth.passwords import hash_password", "may import"),
        ("app/signals/service.py", "from app.models import User", "may import"),
        ("app/main.py", "from app.users.service import find_user_by_id", "may import"),
        ("app/signals/dependencies.py", "from app.signals import crud", "may import"),
        ("app/signals/jobs.py", "from app.signals.dependencies import OwnedSignal", "may import"),
        ("app/signals/indicators.py", "from app.signals import crud", "may import"),
        ("app/signals/indicators.py", "from app.signals.engine.crud import select_signals", "may import"),
        ("app/signals/crud.py", "from app.signals.errors import SignalError", "may import"),
        ("app/signals/schemas.py", "from app.signals.service import find_signal", "may import"),
        ("app/signals/types.py", "from app.signals.service import find_signal", "may import"),
        ("app/signals/errors.py", "from app.signals.types import SignalKind", "may import"),
        ("app/signals/service.py", "from app.cli.types import ExitCode", "may import"),
        ("app/cli/run_candle_worker.py", "from app.market_data import crud", "may import"),
        ("app/models.py", "from app.users.service import find_user_by_id", "may import"),
        ("app/worker.py", "from app.market_data.types import MinuteCandle", "may import"),
        ("app/signals/service.py", "from app.signals.engine.jobs import scan_market", "let the CLI or a worker run the job"),
        ("app/signals/crud.py", "from app.signals.engine.router import router", "only main.py imports a router"),
        ("app/signals/crud.py", "from app.signals.engine.schemas import SignalResponse", "use the feature's types.py or models.py"),
        ("app/signals/service.py", "from app.signals.jobs import crud", "let the CLI or a worker run the job"),
        ("app/signals/engine/crud.py", "from app.signals.errors import SignalError", "may import"),
        ("app/signals/service.py", "from app.users.engine.service import run", "may import"),
        ("app/signals/dependencies.py", "from app.signals.dependencies import crud", "let the feature's service.py run the query"),
        ("app/signals/service.py", "import app.auth.service", "write `from app.auth import service`"),
        ("app/signals/service.py", "import app.signals.crud", "write `from app.signals import crud`"),
        ("app/signals/service.py", "import app.core.db", "write `from app.core import db`"),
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
        ("app/signals/service.py", "import app.signals.crud as signals_crud\nsignals_crud.select_signals"),
        ("app/signals/service.py", "from importlib.resources import files"),
        ("app/cli/export.py", "from app.main import build_api"),
        ("app/cli/run_candle_worker.py", "from app.market_data.jobs import CandleWorker"),
        ("app/signals/service.py", "from app.market_data.types import MinuteCandle"),
        ("app/signals/crud.py", "from app.users.models import User"),
        ("app/signals/dependencies.py", "from app.auth.dependencies import CurrentUser"),
        ("app/signals/jobs.py", "from app.signals import crud\ncrud.select_signals"),
        ("app/signals/service.py", "from app.signals.engine.scanner import scan"),
        ("app/cli/create_admin.py", "from app.auth.schemas import MIN_PASSWORD_LENGTH"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []


@pytest.mark.parametrize(("source", "expected_problem"), IMPORTS_OF_ANOTHER_FEATURES_CRUD)
def test_every_way_to_import_another_features_crud_is_caught(source: str, expected_problem: str) -> None:
    problems = broken_rules("app/signals/service.py", source)

    assert len(problems) == 1
    assert expected_problem in problems[0]


@pytest.mark.parametrize(
    ("path", "imported_module"), [("app/cli/create_admin.py", "app.auth.dependencies"), ("app/signals/service.py", "app.cli.jobs")]
)
def test_advice_is_only_for_imports_between_feature_files(path: str, imported_module: str) -> None:
    problems = broken_rules(path, f"from {imported_module} import run")

    assert problems == [f"{imported_module}.run: not something {path} may import"]


def test_no_features_import_each_other_in_a_circle() -> None:
    circle = feature_circle({path: (BACKEND_FOLDER / path).read_text() for path in APP_FILES})

    assert circle == [], "Move what they share into the feature that both may use, or into app/core/ if it has no business rules"


@pytest.mark.parametrize(
    ("imports", "circle"),
    [
        ({"signals": "users", "users": "signals"}, {"signals -> users", "users -> signals"}),
        (
            {"signals": "portfolio", "portfolio": "users", "users": "signals"},
            {"signals -> portfolio", "portfolio -> users", "users -> signals"},
        ),
    ],
)
def test_a_circle_is_reported_in_import_order(imports: dict[str, str], circle: set[str]) -> None:
    sources = {f"app/{importer}/service.py": f"from app.{imported}.types import Row" for importer, imported in imports.items()}

    features = feature_circle(sources)

    assert {f"{importer} -> {imported}" for importer, imported in pairwise(features)} == circle


def test_a_circle_is_found_when_a_feature_imports_several() -> None:
    sources = {
        "app/signals/service.py": "from app.users.types import Row\nfrom app.portfolio.types import Row",
        "app/users/service.py": "from app.signals.types import Row",
    }

    assert set(feature_circle(sources)) == {"signals", "users"}


@pytest.mark.parametrize(
    "sources",
    [
        {"app/signals/service.py": "from app.users.types import Row", "app/portfolio/service.py": "from app.users.types import Row"},
        {"app/signals/service.py": "from app.signals.types import Row"},
        {"app/signals/service.py": "import app"},
    ],
)
def test_imports_without_a_circle_pass(sources: dict[str, str]) -> None:
    assert feature_circle(sources) == []
