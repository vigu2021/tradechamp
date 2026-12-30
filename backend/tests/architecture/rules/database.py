import ast
import re
from collections.abc import Iterator
from typing import Final

from tests.architecture.code_files import imported_names

SQLALCHEMY_OUTSIDE_CRUD: Final = ("sqlalchemy.ext.asyncio.AsyncSession", "sqlalchemy.exc")
DATABASE_HANDLE_NAME: Final = re.compile(r"(^|[._])(database|db)_(session|connection|engine)$")
DATABASE_HANDLE_TYPE: Final = re.compile(r"\b(AsyncSession|AsyncConnection|AsyncEngine|DatabaseSession|DatabaseEngine)\b")
SESSION_FACTORY_NAME: Final = re.compile(r"session_factory(\(.*\))?$")
SESSION_FACTORY_TYPE: Final = re.compile(r"\b(DatabaseSessionFactory|async_sessionmaker)\b")
HANDLE_USE_OUTSIDE_CRUD: Final = {"commit", "rollback", "close", "dispose"}
QUERY_BUILDERS: Final = {"sqlalchemy.select", "sqlalchemy.insert", "sqlalchemy.update", "sqlalchemy.delete"}
SELECT_FUNCTIONS: Final = {"select", "sqlalchemy.select", "sa.select"}
TRANSACTION_ENDINGS: Final = {"commit", "rollback", "close", "begin"}


def database_problems(path: str, tree: ast.Module) -> Iterator[str]:
    yield from _renamed_handle_problems(tree)

    if path.endswith("/crud.py"):
        yield from _transaction_problems(tree)
        yield from _missing_from_problems(tree)
    elif path.endswith("/models.py"):
        yield from _model_query_problems(tree)
        yield from _handle_problems(tree)
    elif not path.startswith("app/core/"):
        yield from _query_problems(tree)
        yield from _handle_problems(tree)


def shared_commits(sources: dict[str, str]) -> list[str]:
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


def database_handles(tree: ast.Module) -> set[str]:
    """Every expression that holds a session, connection or engine: by its type, its name, or where its value came from."""
    names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Name | ast.Attribute)}
    factories = _annotated_with(tree, SESSION_FACTORY_TYPE) | set(filter(SESSION_FACTORY_NAME.search, names))
    handles = _annotated_with(tree, DATABASE_HANDLE_TYPE) | set(filter(DATABASE_HANDLE_NAME.search, names))

    all_bindings = list(bindings(tree))
    for _ in all_bindings:
        for target, value in all_bindings:
            if ast.unparse(value) in factories:
                factories.add(target)
            if ast.unparse(value) in handles or _makes_a_session(value, factories):
                handles.add(target)
    return handles


def bindings(tree: ast.Module) -> Iterator[tuple[str, ast.expr]]:
    """Each place a value gets a name, as the name and the value: `rows = run()` gives `rows` and `run()`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            yield from ((ast.unparse(target), node.value) for target in node.targets)
        if isinstance(node, ast.AnnAssign) and node.value:
            yield ast.unparse(node.target), node.value
        if isinstance(node, ast.NamedExpr):
            yield node.target.id, node.value
        if isinstance(node, ast.withitem) and node.optional_vars:
            yield ast.unparse(node.optional_vars), node.context_expr


def _renamed_handle_problems(tree: ast.Module) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.asname and DATABASE_HANDLE_TYPE.search(node.name):
            yield f"line {node.lineno}: {node.name} keeps its name, so a session can be recognised"


def _transaction_problems(tree: ast.Module) -> Iterator[str]:
    handles = database_handles(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in TRANSACTION_ENDINGS and ast.unparse(node.value) in handles:
            yield f"line {node.lineno}: crud.py never calls {node.attr}, its caller does"


def _missing_from_problems(tree: ast.Module) -> Iterator[str]:
    next_call_names = {node.value: node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or ast.unparse(node.func) not in SELECT_FUNCTIONS:
            continue
        next_call_name = next_call_names.get(node)
        # `select(1)` only asks whether Postgres answers, but `select(1).where(User.is_active)` reads a table.
        reads_no_table = next_call_name in (None, "limit") and all(isinstance(argument, ast.Constant) for argument in node.args)
        if next_call_name != "select_from" and not reads_no_table:
            yield f"line {node.lineno}: every select names its table right after it: select(...).select_from(User)"


def _model_query_problems(tree: ast.Module) -> Iterator[str]:
    used_names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    for name in QUERY_BUILDERS & {*imported_names(tree), *used_names}:
        yield f"{name}: a model declares its table, only crud.py builds queries"


def _query_problems(tree: ast.Module) -> Iterator[str]:
    for name in imported_names(tree):
        is_allowed = any(name == allowed or name.startswith(f"{allowed}.") for allowed in SQLALCHEMY_OUTSIDE_CRUD)
        if name.split(".")[0] in {"sqlalchemy", "psycopg"} and not is_allowed:
            yield f"{name}: only crud.py builds or runs queries"

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "sqlalchemy" and node.attr != "exc":
            yield f"line {node.lineno}: only crud.py uses sqlalchemy.{node.attr}"
        if isinstance(node, ast.Attribute) and node.attr == "__table__":
            yield f"line {node.lineno}: only crud.py builds queries"


def _handle_problems(tree: ast.Module) -> Iterator[str]:
    handles = database_handles(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = ast.unparse(node.value)
        if owner in handles and node.attr not in HANDLE_USE_OUTSIDE_CRUD:
            yield f"line {node.lineno}: only crud.py calls {owner}.{node.attr}"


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
    return {*imported_names(tree), *reached}


def _makes_a_session(value: ast.expr, factories: set[str]) -> bool:
    if not isinstance(value, ast.Call):
        return False
    factory = ast.unparse(value.func)
    return factory in factories or SESSION_FACTORY_NAME.search(factory) is not None


def _annotated_with(tree: ast.Module, type_pattern: re.Pattern[str]) -> set[str]:
    annotations = [(node.arg, node.annotation) for node in ast.walk(tree) if isinstance(node, ast.arg) and node.annotation]
    annotations += [(ast.unparse(node.target), node.annotation) for node in ast.walk(tree) if isinstance(node, ast.AnnAssign)]
    return {name for name, annotation in annotations if type_pattern.search(ast.unparse(annotation))}
