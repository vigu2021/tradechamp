import ast

import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.code_files import APP_FILES, BACKEND_FOLDER, imported_names
from tests.architecture.rules.database import shared_commits


@pytest.mark.parametrize(
    ("path", "source"),
    [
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
        (
            "app/signals/service.py",
            "async def find(database_session):\n    session: Any = database_session\n    await session.get(User, 1)",
        ),
        (
            "app/signals/service.py",
            "async def find(database_session):\n    if session := database_session:\n        await session.get(User, 1)",
        ),
        ("app/signals/service.py", "async def find(database_engine):\n    database_engine.connect()"),
        ("app/signals/crud.py", "async def insert_signal(database_session): await database_session.commit()"),
        ("app/signals/crud.py", "async def insert_signal(database_session):\n    async with database_session.begin(): ..."),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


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
        ("app/signals/crud.py", "from sqlalchemy import select\nselect(Signal.close)"),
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
