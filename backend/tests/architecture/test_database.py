import ast

import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.code_files import APP_FILES, BACKEND_FOLDER, imported_names
from tests.architecture.rules.database import shared_commits


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "from sqlalchemy.ext.asyncio import AsyncSession as Session", "AsyncSession keeps its name"),
        ("app/signals/crud.py", "from app.core.db import DatabaseSession as Session", "DatabaseSession keeps its name"),
        ("app/signals/models.py", "from sqlalchemy import select", "a model declares its table"),
        ("app/signals/models.py", "import sqlalchemy\nsqlalchemy.select(Signal)", "a model declares its table"),
        ("app/signals/models.py", "async def find(session: AsyncSession): await session.get(Signal, 1)", "only crud.py calls"),
        ("app/signals/service.py", "query = User.__table__.select()", "line 1: only crud.py builds queries"),
        ("app/signals/service.py", "from sqlalchemy import select", "only crud.py builds or runs queries"),
        ("app/signals/service.py", "from sqlalchemy.ext.asyncio import create_async_engine", "only crud.py builds or runs queries"),
        ("app/signals/service.py", "import sqlalchemy.exc\nsqlalchemy.text('SELECT 1')", "only crud.py uses"),
        ("app/signals/service.py", "import psycopg", "only crud.py builds or runs queries"),
        (
            "app/signals/service.py",
            "async def find(database_session: AsyncSession): await database_session.get(User, 1)",
            "only crud.py calls",
        ),
        ("app/signals/service.py", "async def find(db: AsyncSession): await db.scalar(query)", "only crud.py calls"),
        ("app/signals/router.py", "async def find(db: DatabaseSession): await db.execute(query)", "only crud.py calls"),
        (
            "app/signals/service.py",
            "async def find(factory: DatabaseSessionFactory):\n    async with factory() as db:\n        await db.get(User, 1)",
            "only crud.py calls",
        ),
        (
            "app/signals/service.py",
            "async def find():\n    async with state.database_session_factory() as db:\n        await db.scalars(query)",
            "only crud.py calls",
        ),
        ("app/signals/service.py", "async def find():\n    db: AsyncSession = make()\n    await db.execute(query)", "only crud.py calls"),
        (
            "app/signals/service.py",
            "class Reader:\n    def __init__(self, db: AsyncSession):\n        self.db = db\n    async def find(self):\n        await self.db.get(User, 1)",
            "only crud.py calls",
        ),
        (
            "app/signals/service.py",
            "async def find(database_session):\n    session: Any = database_session\n    await session.get(User, 1)",
            "only crud.py calls",
        ),
        (
            "app/signals/service.py",
            "async def find(database_session):\n    if session := database_session:\n        await session.get(User, 1)",
            "only crud.py calls",
        ),
        ("app/signals/service.py", "async def find(database_engine):\n    database_engine.connect()", "only crud.py calls"),
        ("app/signals/crud.py", "async def insert_signal(database_session): await database_session.commit()", "crud.py never calls"),
        (
            "app/signals/crud.py",
            "async def insert_signal(database_session):\n    async with database_session.begin(): ...",
            "crud.py never calls",
        ),
        ("app/signals/crud.py", "from sqlalchemy import select\nselect(Signal)", "every select names its table"),
        ("app/signals/crud.py", "import sqlalchemy\nsqlalchemy.select(Signal)", "every select names its table"),
        ("app/signals/crud.py", "import sqlalchemy as sa\nsa.select(Signal)", "every select names its table"),
        (
            "app/signals/crud.py",
            "from sqlalchemy import func, select\nselect(func.count()).where(Signal.is_open)",
            "every select names its table",
        ),
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nselect(1).where(User.email == email).exists()",
            "every select names its table",
        ),
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nselect(1).filter(User.email == email).exists()",
            "every select names its table",
        ),
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nselect(User.id, select(Signal.close).scalar_subquery()).select_from(User)",
            "line 2: every select names its table",
        ),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nasync def select_one(database_session): await database_session.scalar(select(1))",
        ),
        ("app/signals/service.py", "async def save(database_session: AsyncSession): await database_session.commit()"),
        ("app/signals/service.py", "async def save(database_session: AsyncSession): await database_session.rollback()"),
        ("app/signals/engine.py", "def run(engine: SignalEngine, signal_engine):\n    engine.evaluate(rows)\n    signal_engine.start()"),
        ("app/signals/feed.py", "async def read(connection: WebSocket): await connection.receive_text()"),
        ("app/signals/feed.py", "async def read(http_session): await http_session.get('/klines')"),
        ("app/signals/crud.py", "from sqlalchemy import select\nselect(Signal.close).select_from(Signal)"),
        ("app/signals/crud.py", "from sqlalchemy import select\nselect(Signal.close).select_from(Signal).join(User).where(User.is_active)"),
        ("app/signals/crud.py", "async def select_signals(found_rows): await found_rows.close()"),
        ("app/signals/models.py", "from sqlalchemy import BigInteger, func, text"),
        ("app/signals/service.py", "async def save(pipeline): await pipeline.execute()"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []


def test_no_feature_builds_on_a_service_that_commits() -> None:
    assert shared_commits({path: (BACKEND_FOLDER / path).read_text() for path in APP_FILES}) == []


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

    assert bool(shared_commits({"app/users/service.py": users_service, path: source})) is is_caught


def test_every_models_file_is_listed_in_app_models() -> None:
    listed_names = set(imported_names(ast.parse((BACKEND_FOLDER / "app/models.py").read_text())))
    models_files = [path for path in APP_FILES if path.endswith("/models.py") and path != "app/models.py"]

    for module in (path.removesuffix(".py").replace("/", ".") for path in models_files):
        assert any(name == module or name.startswith(f"{module}.") for name in listed_names), f"{module} is missing from app/models.py"
