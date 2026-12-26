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
DISCOVERED_ERRORS_FILE: Final = re.compile(r"app/\w+/errors\.py")
UTC_DATE_TIME_FILE: Final = "app/core/time.py"
IMPORTLIB_MODULES_THAT_ONLY_READ: Final = ("importlib.resources", "importlib.metadata")
SQLALCHEMY_OUTSIDE_CRUD: Final = ("sqlalchemy.ext.asyncio.AsyncSession", "sqlalchemy.exc")
DATABASE_HANDLE_NAME: Final = re.compile(r"(^|[._])(database|db)_(session|connection|engine)$")
DATABASE_HANDLE_TYPE: Final = re.compile(r"\b(AsyncSession|AsyncConnection|AsyncEngine|DatabaseSession|DatabaseEngine)\b")
SESSION_FACTORY_NAME: Final = re.compile(r"session_factory(\(.*\))?$")
SESSION_FACTORY_TYPE: Final = re.compile(r"\b(DatabaseSessionFactory|async_sessionmaker)\b")
HANDLE_USE_OUTSIDE_CRUD: Final = {"commit", "rollback", "close", "dispose"}
QUERY_BUILDERS: Final = {"sqlalchemy.select", "sqlalchemy.insert", "sqlalchemy.update", "sqlalchemy.delete"}
TRANSACTION_ENDINGS: Final = {"commit", "rollback", "close", "begin"}
LOGGER: Final = re.compile(r"(^|[._])(log|logger)(\.|$)|get_logger\(")
LOG_METHODS: Final = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "msg"}
EVENT_NAME: Final = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")
SKIPPED_TEST: Final = re.compile(r"pytest\.(mark\.)?(skip|skipif|xfail|importorskip)")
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


@pytest.mark.parametrize("path", TEST_FILES)
def test_no_test_is_skipped(path: str) -> None:
    assert _skipped_tests((BACKEND_FOLDER / path).read_text()) == []


@pytest.mark.parametrize(
    "source",
    [
        "@pytest.mark.skip\ndef test_a(): ...",
        "@pytest.mark.skipif(True, reason='slow')\ndef test_a(): ...",
        "pytestmark = pytest.mark.xfail",
        "def test_a():\n    pytest.skip('later')",
        "from pytest import skip",
    ],
)
def test_every_way_to_skip_a_test_is_caught(source: str) -> None:
    assert _skipped_tests(source) != []


def test_no_feature_builds_on_a_service_that_commits() -> None:
    assert _shared_commits({path: (BACKEND_FOLDER / path).read_text() for path in APP_FILES}) == []


@pytest.mark.parametrize(
    ("path", "source", "is_caught"),
    [
        ("app/signals/service.py", "from app.users.service import create_user", True),
        ("app/signals/service.py", "from app.users import service\nservice.create_user()", True),
        ("app/signals/service.py", "from app.users import service as users\nusers.create_user()", True),
        ("app/signals/service.py", "from app.users.service import find_user", False),
        ("app/users/router.py", "from app.users.service import create_user", False),
        ("app/cli/create_user.py", "from app.users.service import create_user", False),
    ],
)
def test_building_on_another_features_commit_is_caught(path: str, source: str, is_caught: bool) -> None:
    users_service = """
async def create_user(database_session: AsyncSession): await database_session.commit()
async def find_user(database_session: AsyncSession): await crud.select_user(database_session)
"""

    assert bool(_shared_commits({"app/users/service.py": users_service, path: source})) is is_caught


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
        ("app/signals/service.py", "from sqlalchemy.ext.asyncio import AsyncSession as Session"),
        ("app/signals/crud.py", "from app.core.db import DatabaseSession as Session"),
        ("app/signals/models.py", "from sqlalchemy import select"),
        ("app/signals/models.py", "import sqlalchemy\nsqlalchemy.select(Signal)"),
        ("app/signals/models.py", "async def find(session: AsyncSession): await session.get(Signal, 1)"),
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
        ("app/signals/service.py", "class SignalError(ErrorCode): ..."),
        ("app/signals/live/errors.py", "class LiveError(codes.ErrorCode): ..."),
        ("app/signals/service.py", "MAX_ROWS = 500"),
        ("app/signals/service.py", "MAX_ROWS: int = 500"),
        ("app/signals/service.py", "_MAX_ROWS: Final = 500"),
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
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=str(error))"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error)"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=f'got {error}')"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', reason=error.args)"),
        ("app/signals/service.py", "from datetime import datetime\ndef close(at: datetime): ..."),
        ("app/signals/service.py", "from datetime import datetime\ndef closed_at() -> datetime | None: ..."),
        ("app/signals/service.py", "from datetime import datetime as moment\ndef close(at: moment): ..."),
        ("app/signals/service.py", "import datetime\ndef close(at: datetime.datetime): ..."),
        ("app/signals/service.py", "import datetime as dt\ndef close(at: dt.datetime): ..."),
        ("app/signals/service.py", "from datetime import datetime\ntype CloseTimes = list[datetime]"),
        ("app/signals/schemas.py", "from datetime import datetime\nclass Signal:\n    closed_at: datetime"),
        ("app/signals/models.py", "from datetime import datetime\nclass Signal(Base):\n    closed_at: Mapped[datetime] = mapped_column()"),
        ("app/core/clock.py", "from datetime import datetime\ndef now() -> datetime: ..."),
        ("app/signals/service.py", "from app.core.time import UtcDateTime\nclosed_at = UtcDateTime(moment)"),
        ("app/signals/service.py", "from app.core import time\nclosed_at = time.UtcDateTime(moment)"),
        ("app/signals/service.py", "from app.core.time import UtcDateTime as Moment"),
        ("app/signals/service.py", "closed_at = cast(UtcDateTime, moment)"),
        ("app/signals/service.py", "closed_at = typing.cast('UtcDateTime', moment)"),
        ("app/signals/service.py", "without_time_zone = closed_at.replace(tzinfo=None)"),
        ("app/signals/service.py", "local_time = closed_at.astimezone(new_york)"),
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
        ("app/signals/engine.py", "def run(engine: SignalEngine, signal_engine):\n    engine.evaluate(rows)\n    signal_engine.start()"),
        ("app/signals/feed.py", "async def read(connection: WebSocket): await connection.receive_text()"),
        ("app/signals/feed.py", "async def read(http_session): await http_session.get('/klines')"),
        ("app/signals/crud.py", "from sqlalchemy import select\nselect(Signal.close)"),
        ("app/signals/crud.py", "async def read(found_rows): await found_rows.close()"),
        ("app/cli/export.py", "from app.main import build_api"),
        ("app/signals/service.py", "import typing\nMAX_ROWS: typing.Final = 500"),
        ("app/signals/models.py", "from sqlalchemy import BigInteger, func, text"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', exc_info=error)"),
        ("app/signals/service.py", "try: ...\nexcept OSError as error:\n    log.error('failed', exception_type=type(error).__name__)"),
        ("app/signals/service.py", "T = TypeVar('T')"),
        ("app/signals/service.py", "async def save(pipeline): await pipeline.execute()"),
        ("app/signals/errors.py", "class SignalError(ErrorCode): ..."),
        ("app/signals/service.py", "from datetime import UTC, datetime\nclosed_at = to_utc(datetime.now(UTC))"),
        ("app/signals/service.py", "from datetime import timedelta\ndef close(at: UtcDateTime, delay: timedelta): ..."),
        ("app/signals/service.py", "day_start = closed_at.replace(hour=0, minute=0)\nsymbol = name.replace('-', '')"),
        ("app/signals/service.py", "price = cast(Decimal, value)"),
        ("app/signals/router.py", "async def read(until: AwareDatetime): await read_candles(until=to_utc(until))"),
        ("app/core/time.py", "from datetime import datetime\ndef to_utc(moment: datetime): return UtcDateTime(moment)"),
        ("app/signals/service.py", "MAX_ROWS: Final[int] = 500"),
        ("app/signals/service.py", "log.info('signal_opened', signal_id=signal_id)"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert _broken_rules(path, source) == []


def _broken_rules(path: str, source: str) -> list[str]:
    tree = ast.parse(source)
    problems = [
        *_import_problems(path, tree),
        *_constant_problems(tree),
        *_log_problems(tree),
        *_error_code_problems(path, tree),
        *_time_problems(path, tree),
        *_switched_off_checks(source),
    ]
    if path.endswith("/crud.py"):
        problems += _transaction_problems(tree)
    elif path.endswith("/models.py"):
        problems += [*_model_query_problems(tree), *_handle_problems(tree)]
    elif not path.startswith("app/core/"):
        problems += [*_query_problems(tree), *_handle_problems(tree)]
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
        if isinstance(node, ast.alias) and node.asname and DATABASE_HANDLE_TYPE.search(node.name):
            yield f"line {node.lineno}: {node.name} keeps its name, so a session can be recognised"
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

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "sqlalchemy" and node.attr != "exc":
            yield f"line {node.lineno}: only crud.py uses sqlalchemy.{node.attr}"
        if isinstance(node, ast.Attribute) and node.attr == "__table__":
            yield f"line {node.lineno}: only crud.py builds queries"


def _model_query_problems(tree: ast.Module) -> Iterator[str]:
    used_names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    for name in QUERY_BUILDERS & {*_imported_names(tree), *used_names}:
        yield f"{name}: a model declares its table, only crud.py builds queries"


def _handle_problems(tree: ast.Module) -> Iterator[str]:
    database_handles = _database_handles(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = ast.unparse(node.value)
        if owner in database_handles and node.attr not in HANDLE_USE_OUTSIDE_CRUD:
            yield f"line {node.lineno}: only crud.py calls {owner}.{node.attr}"


def _transaction_problems(tree: ast.Module) -> Iterator[str]:
    database_handles = _database_handles(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in TRANSACTION_ENDINGS and ast.unparse(node.value) in database_handles:
            yield f"line {node.lineno}: crud.py never calls {node.attr}, its caller does"


def _shared_commits(sources: dict[str, str]) -> list[str]:
    """Functions that commit but are used by another feature, whose own work would then be saved half done.

    The CLI may use them: a command is itself the outermost step.
    """
    trees = {path: ast.parse(source) for path, source in sources.items()}
    committing_functions = {
        (path.split("/")[1], f"{path.removesuffix('.py').replace('/', '.')}.{function.name}")
        for path, tree in trees.items()
        for function in ast.walk(tree)
        if isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef) and path.count("/") > 1
        if any(isinstance(node, ast.Attribute) and node.attr == "commit" for node in ast.walk(function))
    }
    return [
        f"{path} uses {function_name}, which commits"
        for path, tree in trees.items()
        for feature, function_name in committing_functions
        if path.split("/")[1] not in {feature, "cli"} and function_name in _used_names(tree)
    ]


def _used_names(tree: ast.Module) -> set[str]:
    """Imported names, and what is reached through them: `service.create_user` gives `app.users.service.create_user`."""
    imported_as = {
        alias.asname or alias.name: f"{node.module}.{alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    reached = {
        f"{imported_as.get(ast.unparse(node.value), ast.unparse(node.value))}.{node.attr}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
    }
    return {*_imported_names(tree), *reached}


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


def _error_code_problems(path: str, tree: ast.Module) -> Iterator[str]:
    if path == ERROR_DISCOVERY_FILE or DISCOVERED_ERRORS_FILE.fullmatch(path):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(ast.unparse(base).endswith("ErrorCode") for base in node.bases):
            yield f"{node.name}: error codes go in app/<feature>/errors.py, or the web never learns them"


def _time_problems(path: str, tree: ast.Module) -> Iterator[str]:
    if path == UTC_DATE_TIME_FILE:
        return

    datetime_names = _names_of_datetime(tree)
    for annotation in _annotations(tree):
        if any(ast.unparse(node) in datetime_names for node in ast.walk(annotation)):
            yield f"line {annotation.lineno}: the type of a time is UtcDateTime, never datetime"

    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name == "UtcDateTime" and node.asname:
            yield f"line {node.lineno}: UtcDateTime keeps its name, so it can be recognised"
        if isinstance(node, ast.Call):
            yield from _time_call_problems(node)


def _time_call_problems(call: ast.Call) -> Iterator[str]:
    """ty doesn't notice a changed time zone: to it, the result is still a `UtcDateTime`."""
    function_name = ast.unparse(call.func).split(".")[-1]
    if function_name == "UtcDateTime" or (function_name == "cast" and "UtcDateTime" in ast.unparse(call.args[0])):
        yield f"line {call.lineno}: this checks nothing, use to_utc"
    if function_name == "astimezone" or (function_name == "replace" and any(field.arg == "tzinfo" for field in call.keywords)):
        yield f"line {call.lineno}: only to_utc changes a time zone"


def _names_of_datetime(tree: ast.Module) -> set[str]:
    """What this file calls `datetime.datetime`, which depends on how it was imported."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {f"{alias.asname or alias.name}.datetime" for alias in node.names if alias.name == "datetime"}
        if isinstance(node, ast.ImportFrom) and node.module == "datetime":
            names |= {alias.asname or alias.name for alias in node.names if alias.name == "datetime"}
    return names


def _annotations(tree: ast.Module) -> Iterator[ast.expr]:
    for node in ast.walk(tree):
        if isinstance(node, ast.arg | ast.AnnAssign) and node.annotation:
            yield node.annotation
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.returns:
            yield node.returns
        if isinstance(node, ast.TypeAlias):
            yield node.value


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
    exceptions = {node.name for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler) and node.name}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and LOGGER.search(ast.unparse(node.func.value))):
            continue
        if node.func.attr not in LOG_METHODS and node.func.attr.removeprefix("a") not in LOG_METHODS:
            continue

        for field in node.keywords:
            if field.arg != "exc_info" and _holds_an_exceptions_text(field.value, exceptions):
                yield f"line {node.lineno}: {field.arg} can hold private data from the exception's text, use exc_info"

        match node.args:
            case [ast.Constant(value=str(event))] if EVENT_NAME.fullmatch(event):
                continue
            case _:
                yield f"line {node.lineno}: a log event is one fixed snake_case name, the rest are keyword fields"


def _holds_an_exceptions_text(value: ast.expr, exceptions: set[str]) -> bool:
    """`type(error)` is the one safe use: its text and attributes can hold a URL, an email or SQL values."""
    if isinstance(value, ast.Name):
        return value.id in exceptions
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "type":
        return False
    return any(_holds_an_exceptions_text(child, exceptions) for child in ast.iter_child_nodes(value) if isinstance(child, ast.expr))


def _skipped_tests(source: str) -> list[str]:
    tree = ast.parse(source)
    used_names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    return [f"{name}: a test is fixed, never skipped" for name in {*_imported_names(tree), *used_names} if SKIPPED_TEST.fullmatch(name)]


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
