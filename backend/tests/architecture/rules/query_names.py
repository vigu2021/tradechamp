import ast
from collections.abc import Iterator
from typing import Final, TypeIs

from tests.architecture.rules.database import bindings, database_handles

QUERY_KINDS: Final = ("select_", "insert_", "update_", "delete_")
METHODS_THAT_RETURN_ROWS: Final = {"execute", "scalars", "stream", "stream_scalars"}
METHODS_THAT_RUN_A_QUERY: Final = {*METHODS_THAT_RETURN_ROWS, "scalar"}


def query_name_problems(path: str, tree: ast.Module) -> Iterator[str]:
    if not path.endswith("/crud.py"):
        return

    sessions = database_handles(tree)

    yield from _function_name_problems(tree)
    yield from _statement_name_problems(tree, sessions)
    yield from _rows_name_problems(tree, sessions)


def _function_name_problems(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and not node.name.startswith(("_", *QUERY_KINDS)):
            yield f"line {node.lineno}: {node.name} is named after its query: select_, insert_, update_ or delete_"


def _statement_name_problems(tree: ast.Module, sessions: set[str]) -> Iterator[str]:
    imported = _names_made_by_imports(tree)

    for node in ast.walk(tree):
        if not _is_session_call(node, sessions, METHODS_THAT_RUN_A_QUERY):
            continue
        for query in _queries_given_to(node):
            variable = _variable_it_starts_from(query)
            starts_from_an_import = variable in imported and not isinstance(query, ast.Name)
            if variable not in {None, "statement"} and not starts_from_an_import:
                yield f"line {node.lineno}: a variable that holds a query is called statement, not {variable}"


def _rows_name_problems(tree: ast.Module, sessions: set[str]) -> Iterator[str]:
    for variable, value in bindings(tree):
        if not isinstance(value, ast.Await) or not _is_session_call(value.value, sessions, METHODS_THAT_RETURN_ROWS):
            continue
        # Unpacked values, as in `(user,) = ...`, are no longer the rows, so they have names of their own.
        is_unpacked = variable.startswith(("(", "["))
        if not is_unpacked and variable.split(".")[-1] != "rows":
            yield f"line {value.lineno}: what a query returns is called rows, not {variable}"


def _is_session_call(node: ast.AST, sessions: set[str], methods: set[str]) -> TypeIs[ast.Call]:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    return node.func.attr in methods and ast.unparse(node.func.value) in sessions


def _queries_given_to(call: ast.Call) -> list[ast.expr]:
    """The query is the first argument, or the one named `statement`."""
    named_statement = [argument.value for argument in call.keywords if argument.arg == "statement"]
    return [*call.args[:1], *named_statement]


def _variable_it_starts_from(query: ast.expr) -> str | None:
    """`query.where(...).limit(1)` starts from `query`, and `select(User).limit(1)` from no variable."""
    start = query
    while isinstance(start, ast.Attribute | ast.Call):
        if isinstance(start, ast.Call) and isinstance(start.func, ast.Name):
            return None
        start = start.func if isinstance(start, ast.Call) else start.value
    return start.id if isinstance(start, ast.Name) else None


def _names_made_by_imports(tree: ast.Module) -> set[str]:
    """`sqlalchemy.select(User)` starts from a module, and `User.__table__.select()` from a class: neither is a variable."""
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
    return {alias.asname or alias.name.split(".")[0] for node in imports for alias in node.names}
