import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("source", "expected_problem"),
    [
        ("async def find_user(database_session): ...", "is named after its query"),
        ("async def user_by_email(database_session): ...", "is named after its query"),
        ("def build_query(): ...", "is named after its query"),
        ("async def select_user(database_session, query): return await database_session.scalar(query)", "is called statement"),
        ("async def select_user(db: AsyncSession, query): return await db.scalar(query)", "is called statement"),
        ("async def select_users(database_session, query): return await database_session.scalars(query.limit(5))", "is called statement"),
        ("async def select_users(database_session, query): return await database_session.execute(statement=query)", "is called statement"),
        (
            "async def insert_users(database_session, query, new_rows): await database_session.execute(query, new_rows)",
            "is called statement",
        ),
        ("async def select_users(database_session, statement): result = await database_session.execute(statement)", "is called rows"),
        ("async def select_users(database_session, statement): users = await database_session.scalars(statement)", "is called rows"),
        (
            "async def select_users(database_session, statement): result: Result = await database_session.execute(statement)",
            "is called rows",
        ),
        ("async def select_users(database_session, statement): result = await database_session.stream(statement)", "is called rows"),
        (
            "async def select_users(database_session, statement): result = await database_session.stream_scalars(statement)",
            "is called rows",
        ),
        (
            "async def select_users(database_session, statement): return (result := await database_session.execute(statement)).all()",
            "is called rows",
        ),
        (
            "async def select_users(self, database_session, statement): self.result = await database_session.execute(statement)",
            "is called rows",
        ),
        (
            "from app.signals.queries import query\nasync def select_users(database_session): return await database_session.scalars(query)",
            "is called statement",
        ),
    ],
)
def test_each_rule_catches_a_break(source: str, expected_problem: str) -> None:
    problems = broken_rules("app/signals/crud.py", source)

    assert len(problems) == 1
    assert expected_problem in problems[0]


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/crud.py", "async def select_user(database_session, statement): return await database_session.scalar(statement)"),
        ("app/signals/crud.py", "async def select_users(database_session, statement): rows = await database_session.execute(statement)"),
        ("app/signals/crud.py", "async def select_user(database_session, statement): user = await database_session.scalar(statement)"),
        ("app/signals/crud.py", "async def select_user(database_session, statement): (user,) = await database_session.scalars(statement)"),
        ("app/signals/crud.py", "async def select_user(database_session, statement): [user] = await database_session.scalars(statement)"),
        (
            "app/signals/crud.py",
            "async def select_users(database_session, statement):\n    running_query = database_session.execute(statement)\n    rows = await running_query",
        ),
        (
            "app/signals/crud.py",
            "from app.signals.models import Signal\nasync def select_signals(database_session): return await database_session.scalars(Signal.__table__.select())",
        ),
        (
            "app/signals/crud.py",
            "def _newest_signal(): ...\nasync def select_signal(database_session): return await database_session.scalar(_newest_signal())",
        ),
        ("app/signals/crud.py", "async def insert_user_unless_email_taken(database_session): ..."),
        ("app/signals/crud.py", "async def update_user_role(database_session): ..."),
        ("app/signals/crud.py", "async def delete_user(database_session): ..."),
        ("app/signals/crud.py", "def _latest_price(): ..."),
        (
            "app/signals/crud.py",
            "from sqlalchemy import select\nasync def select_user(database_session): return await database_session.scalar(select(1).limit(1))",
        ),
        (
            "app/signals/crud.py",
            "import sqlalchemy\nasync def select_user(database_session): return await database_session.scalar(sqlalchemy.select(1))",
        ),
        ("app/signals/crud.py", "async def select_user(database_session, user_id): return await database_session.get(User, user_id)"),
        ("app/signals/service.py", "async def find_user(): ..."),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
