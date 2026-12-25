"""The structure rules in `backend/CLAUDE.md`, checked on the code itself.

Every file is found by searching the folders, so a new feature is covered without adding it anywhere.
"""

import ast
import io
import re
import tokenize
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

BACKEND_FOLDER: Final = Path(__file__).parents[1]
APP_FILES: Final = [path.relative_to(BACKEND_FOLDER).as_posix() for path in sorted((BACKEND_FOLDER / "app").rglob("*.py"))]
TEST_FILES: Final = [path.relative_to(BACKEND_FOLDER).as_posix() for path in sorted((BACKEND_FOLDER / "tests").rglob("*.py"))]

FILES_OTHER_FEATURES_MAY_IMPORT: Final = {"service", "dependencies", "errors", "schemas", "models"}
ERROR_DISCOVERY_FILE: Final = "app/core/errors/codes.py"
IMPORTLIB_MODULES_THAT_ONLY_READ: Final = ("importlib.resources", "importlib.metadata")
SQLALCHEMY_OUTSIDE_CRUD: Final = ("sqlalchemy.ext.asyncio.AsyncSession", "sqlalchemy.exc")
DATABASE_HANDLE_NAME: Final = re.compile(r"(^|[._])(database|db)_(session|connection|engine)$")
DATABASE_HANDLE_TYPE: Final = re.compile(r"\b(AsyncSession|AsyncConnection|AsyncEngine|DatabaseSession|DatabaseEngine)\b")
SESSION_FACTORY_NAME: Final = re.compile(r"session_factory(\(.*\))?$")
SESSION_FACTORY_TYPE: Final = re.compile(r"\b(DatabaseSessionFactory|async_sessionmaker)\b")
HANDLE_USE_OUTSIDE_CRUD: Final = {"commit", "rollback", "close", "dispose"}
TRANSACTION_ENDINGS: Final = {"commit", "rollback", "close", "begin"}
LOGGER: Final = re.compile(r"(^|[._])(log|logger)(\.|$)|get_logger\(")
LOG_METHODS: Final = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "msg"}
EVENT_NAME: Final = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
CONSTANT_NAME: Final = re.compile(r"_?[A-Z][A-Z0-9]+(_[A-Z0-9]+)*")
FINAL_ANNOTATION: Final = re.compile(r"(typing\.)?Final\b")
SWITCHED_OFF_CHECK: Final = re.compile(
    r"#\s*(noqa|ruff:\s*(noqa|disable|ignore|file-ignore)|(type|ty|pyright|mypy):\s*ignore|pragma:\s*no|fmt:\s*(off|skip))", re.IGNORECASE
)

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


@pytest.mark.parametrize("path", APP_FILES)
def test_the_app_follows_the_structure_rules(path: str) -> None:
    assert _broken_rules(path, (BACKEND_FOLDER / path).read_text()) == []


@pytest.mark.parametrize("path", TEST_FILES)
def test_the_tests_follow_the_rules_for_constants_and_checks(path: str) -> None:
    source = (BACKEND_FOLDER / path).read_text()

    assert [*_constant_problems(ast.parse(source)), *_switched_off_checks(source)] == []


def test_every_models_file_is_listed_in_app_models() -> None:
    listed_names = set(_imported_names(ast.parse((BACKEND_FOLDER / "app/models.py").read_text())))
    models_files = [path for path in APP_FILES if path.endswith("/models.py") and path != "app/models.py"]

    for module in (path.removesuffix(".py").replace("/", ".") for path in models_files):
        assert any(name == module or name.startswith(f"{module}.") for name in listed_names), f"{module} is missing from app/models.py"


@pytest.mark.parametrize("source", IMPORTS_OF_ANOTHER_FEATURES_CRUD)
def test_every_way_to_import_another_features_crud_is_caught(source: str) -> None:
    assert _broken_rules("app/signals/service.py", source) != []


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from app.users.router import router"),
        ("app/signals/service.py", "from app.cli.command import fail"),
        ("app/core/db.py", "from app.users.models import User"),
        ("app/main.py", "from app.users import crud"),
        ("app/signals/service.py", "from app.main import build_api"),
        ("app/signals/crud.py", "from app.users.models import User"),
        ("app/signals/service.py", "query = User.__table__.select()"),
        ("app/signals/service.py", "from sqlalchemy import select"),
        ("app/signals/service.py", "from sqlalchemy.ext.asyncio import create_async_engine"),
        ("app/signals/service.py", "import sqlalchemy.exc\nsqlalchemy.text('SELECT 1')"),
        ("app/signals/service.py", "import psycopg"),
        ("app/signals/service.py", "async def find(database_session: AsyncSession): await database_session.get(User, 1)"),
        ("app/signals/service.py", "async def find(db: AsyncSession): await db.scalar(query)"),
        ("app/signals/router.py", "async def find(db: DatabaseSession): await db.execute(query)"),
        (
            "app/signals/service.py",
            "async def find(factory: DatabaseSessionFactory):\n    async with factory() as db:\n        await db.get(User, 1)",
        ),
        (
            "app/signals/service.py",
            "async def find():\n    async with state.database_session_factory() as db:\n        await db.scalars(query)",
        ),
        ("app/signals/service.py", "async def find():\n    db: AsyncSession = make()\n    await db.execute(query)"),
        (
            "app/signals/service.py",
            "class Reader:\n    def __init__(self, db: AsyncSession):\n        self.db = db\n    async def find(self):\n        await self.db.get(User, 1)",
        ),
        ("app/signals/service.py", "async def find(database_engine):\n    database_engine.connect()"),
        ("app/signals/crud.py", "async def save(database_session): await database_session.commit()"),
        ("app/signals/crud.py", "async def save(database_session):\n    async with database_session.begin(): ..."),
        ("app/signals/service.py", "MAX_CANDLES = 500"),
        ("app/signals/service.py", "MAX_CANDLES: int = 500"),
        ("app/signals/service.py", "_MAX_CANDLES: Final = 500"),
        ("app/signals/service.py", "MIN_PRICE, MAX_PRICE = 1, 10"),
        ("app/signals/service.py", "log.info(f'signal {signal_id}')"),
        ("app/signals/service.py", "log.info(event_name)"),
        ("app/signals/service.py", "log.info('Signal opened')"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id)"),
        ("app/signals/service.py", "log.bind(job='sync').info(f'signal {signal_id}')"),
        ("app/signals/service.py", "async def run(): await log.ainfo(f'signal {signal_id}')"),
        ("app/signals/service.py", "logger.info(f'signal {signal_id}')"),
        ("app/signals/service.py", "request_log.warn(f'signal {signal_id}')"),
        ("app/signals/service.py", "structlog.get_logger().info(f'signal {signal_id}')"),
        ("app/signals/service.py", "import os  # noqa: F401"),
        ("app/signals/service.py", "import os  # needed later  # noqa: F401"),
        ("app/signals/service.py", "# ruff: disable[F401]\nimport os"),
        ("app/signals/service.py", "count = 'one'  # type: ignore[assignment]"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(_broken_rules(path, source)) >= 1


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from app.signals import crud\ncrud.select_signals"),
        ("app/signals/service.py", "from app.users.service import find_user_by_id"),
        ("app/signals/router.py", "from app.auth.dependencies import CurrentUser"),
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nasync def find(database_session): await database_session.scalar(select(1))",
        ),
        ("app/signals/service.py", "async def save(database_session: AsyncSession): await database_session.commit()"),
        ("app/signals/service.py", "async def save(database_session: AsyncSession): await database_session.rollback()"),
        ("app/signals/service.py", "import app.signals.crud\napp.signals.crud.select_signals"),
        ("app/signals/service.py", "from importlib.resources import files"),
        ("app/signals/engine.py", "def run(engine: SignalEngine, signal_engine):\n    engine.evaluate(candle)\n    signal_engine.start()"),
        ("app/signals/feed.py", "async def read(connection: WebSocket): await connection.receive_text()"),
        ("app/signals/feed.py", "async def read(http_session): await http_session.get('/klines')"),
        ("app/candles/crud.py", "from sqlalchemy import select\nselect(Candle.close)"),
        ("app/candles/crud.py", "async def read(candle_rows): await candle_rows.close()"),
        ("app/cli/export.py", "from app.main import build_api"),
        ("app/signals/service.py", "import typing\nMAX_CANDLES: typing.Final = 500"),
        ("app/signals/service.py", "T = TypeVar('T')"),
        ("app/signals/service.py", "async def save(pipeline): await pipeline.execute()"),
        ("app/signals/service.py", "MAX_CANDLES: Final[int] = 500"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id=signal_id)"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert _broken_rules(path, source) == []


def _broken_rules(path: str, source: str) -> list[str]:
    tree = ast.parse(source)
    problems = [*_import_problems(path, tree), *_constant_problems(tree), *_log_problems(tree), *_switched_off_checks(source)]
    if path.endswith("/crud.py"):
        problems += _transaction_problems(tree)
    elif not path.endswith("/models.py") and not path.startswith("app/core/"):
        problems += _query_problems(tree)
    return problems


def _import_problems(path: str, tree: ast.Module) -> Iterator[str]:
    importer = Path(path).parts[1].removesuffix(".py")
    for name in _imported_names(tree):
        module, *inner_names = name.split(".")
        if module == "importlib" and path != ERROR_DISCOVERY_FILE and not name.startswith(IMPORTLIB_MODULES_THAT_ONLY_READ):
            yield "importlib hides what is imported"
        if module == "":
            yield f"{name}: a relative import"
        if module == "app" and not _may_import(path, importer, inner_names):
            yield f"{name}: not something {path} may import"

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "crud" and ast.unparse(node) != f"app.{importer}.crud":
            yield f"line {node.lineno}: reaches a crud.py through another module"
        if isinstance(node, ast.Name) and node.id == "__import__":
            yield f"line {node.lineno}: __import__ hides what is imported"


def _may_import(path: str, importer: str, inner_names: list[str]) -> bool:
    if not inner_names:
        return False

    imported, *file_and_names = inner_names
    if imported in {importer, "core"}:
        return True
    if imported == "main":
        return importer == "cli"
    if importer == "core" or not file_and_names:
        return False

    imported_file = file_and_names[0]
    if imported_file == "router":
        return importer == "main"
    queries_its_tables = imported_file == "models" and path.endswith("/crud.py")
    return not queries_its_tables and imported_file in FILES_OTHER_FEATURES_MAY_IMPORT and file_and_names[-1] not in {"crud", "*"}


def _query_problems(tree: ast.Module) -> Iterator[str]:
    for name in _imported_names(tree):
        is_allowed = any(name == allowed or name.startswith(f"{allowed}.") for allowed in SQLALCHEMY_OUTSIDE_CRUD)
        if name.split(".")[0] in {"sqlalchemy", "psycopg"} and not is_allowed:
            yield f"{name}: only crud.py builds or runs queries"

    database_handles = _database_handles(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = ast.unparse(node.value)
        if owner == "sqlalchemy" and node.attr != "exc":
            yield f"line {node.lineno}: only crud.py uses sqlalchemy.{node.attr}"
        if node.attr == "__table__":
            yield f"line {node.lineno}: only crud.py builds queries"
        if owner in database_handles and node.attr not in HANDLE_USE_OUTSIDE_CRUD:
            yield f"line {node.lineno}: only crud.py calls {owner}.{node.attr}"


def _transaction_problems(tree: ast.Module) -> Iterator[str]:
    database_handles = _database_handles(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in TRANSACTION_ENDINGS and ast.unparse(node.value) in database_handles:
            yield f"line {node.lineno}: crud.py never calls {node.attr}, its caller does"


def _database_handles(tree: ast.Module) -> set[str]:
    """Every expression that holds a session, connection or engine: by its type, its name, or where its value came from."""
    names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Name | ast.Attribute)}
    factories = _annotated_with(tree, SESSION_FACTORY_TYPE) | set(filter(SESSION_FACTORY_NAME.search, names))
    handles = _annotated_with(tree, DATABASE_HANDLE_TYPE) | set(filter(DATABASE_HANDLE_NAME.search, names))

    bindings = list(_bindings(tree))
    for _ in bindings:
        for target, value in bindings:
            if ast.unparse(value) in factories:
                factories.add(target)
            if ast.unparse(value) in handles or _makes_a_session(value, factories):
                handles.add(target)
    return handles


def _makes_a_session(value: ast.expr, factories: set[str]) -> bool:
    if not isinstance(value, ast.Call):
        return False
    factory = ast.unparse(value.func)
    return factory in factories or SESSION_FACTORY_NAME.search(factory) is not None


def _annotated_with(tree: ast.Module, type_pattern: re.Pattern[str]) -> set[str]:
    annotations = [(node.arg, node.annotation) for node in ast.walk(tree) if isinstance(node, ast.arg) and node.annotation]
    annotations += [(ast.unparse(node.target), node.annotation) for node in ast.walk(tree) if isinstance(node, ast.AnnAssign)]
    return {name for name, annotation in annotations if type_pattern.search(ast.unparse(annotation))}


def _bindings(tree: ast.Module) -> Iterator[tuple[str, ast.expr]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            yield from ((ast.unparse(target), node.value) for target in node.targets)
        if isinstance(node, ast.withitem) and node.optional_vars:
            yield ast.unparse(node.optional_vars), node.context_expr


def _constant_problems(tree: ast.Module) -> Iterator[str]:
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            names = [node.id for target in statement.targets for node in ast.walk(target) if isinstance(node, ast.Name)]
            is_final = False
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            names = [statement.target.id]
            is_final = FINAL_ANNOTATION.match(ast.unparse(statement.annotation)) is not None
        else:
            continue

        for name in filter(CONSTANT_NAME.fullmatch, names):
            if not is_final:
                yield f"{name}: a constant is annotated Final"
            if name.startswith("_"):
                yield f"{name}: a constant has no leading underscore"


def _log_problems(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and LOGGER.search(ast.unparse(node.func.value))):
            continue
        if node.func.attr not in LOG_METHODS and node.func.attr.removeprefix("a") not in LOG_METHODS:
            continue

        match node.args:
            case [ast.Constant(value=str(event))] if EVENT_NAME.fullmatch(event):
                continue
            case _:
                yield f"line {node.lineno}: a log event is one fixed snake_case name, the rest are keyword fields"


def _switched_off_checks(source: str) -> Iterator[str]:
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and SWITCHED_OFF_CHECK.search(token.string):
            yield f"line {token.start[0]}: switches a check off"


def _imported_names(tree: ast.Module) -> Iterator[str]:
    """Full dotted names: `from app.users import crud` gives `app.users.crud`. A relative import starts with a dot."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            yield from (f"{'.' * node.level}{node.module or ''}.{alias.name}" for alias in node.names)
