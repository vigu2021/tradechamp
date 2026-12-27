import ast
from collections.abc import Iterator
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Final

from tests.architecture.code_files import imported_names
from tests.architecture.rules.error_codes import ERROR_DISCOVERY_FILE

# The table in `backend/CLAUDE.md`. A "helper" is any file of a feature that has no row of its own.
FEATURE_FILE_IMPORTS: Final[dict[str, set[str]]] = {
    "router": {"service", "dependencies", "schemas", "types", "models", "errors"},
    "dependencies": {"service", "dependencies", "helper", "types", "models", "errors"},
    "jobs": {"service", "crud", "helper", "types", "models", "errors"},
    "service": {"service", "crud", "helper", "types", "models", "errors"},
    "helper": {"helper", "types", "models", "errors"},
    "crud": {"helper", "types", "models"},
    "schemas": {"types", "models"},
    "models": {"types", "models"},
    "types": {"types", "models"},
    "errors": set(),
}
ONLY_FROM_THE_SAME_FEATURE: Final = {"crud", "schemas", "helper"}

# What the code outside the features may import from them.
OUTSIDE_FEATURES_IMPORTS: Final[dict[str, set[str]]] = {
    "main": {"router"},
    "cli": {"service", "jobs", "schemas", "types", "models", "errors"},
    "models": {"models"},
    "core": set(),
}

WHAT_TO_DO_INSTEAD: Final[dict[str, str]] = {
    "crud": "let the feature's service.py run the query",
    "dependencies": "let the route pass the value it needs",
    "jobs": "save what is wanted, and let the CLI or a worker run the job",
    "router": "only main.py imports a router, so move what you need out of it",
    "schemas": "use the feature's types.py or models.py",
}
IMPORTLIB_MODULES_THAT_ONLY_READ: Final = ("importlib.resources", "importlib.metadata")


def import_problems(path: str, tree: ast.Module) -> Iterator[str]:
    for name in imported_names(tree):
        module, *inner_names = name.split(".")
        if module == "importlib" and path != ERROR_DISCOVERY_FILE and not name.startswith(IMPORTLIB_MODULES_THAT_ONLY_READ):
            yield "importlib hides what is imported"
        if module == "":
            yield f"{name}: a relative import"
        if module == "app" and not _may_import(path, inner_names):
            yield f"{name}: not something {path} may import{_advice(path, inner_names)}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from _whole_app_problems(path, node)
        if isinstance(node, ast.Attribute) and node.attr == "crud":
            yield f"line {node.lineno}: reaches a crud.py through another module"
        if isinstance(node, ast.Name) and node.id == "__import__":
            yield f"line {node.lineno}: __import__ hides what is imported"


def feature_circle(sources: dict[str, str]) -> list[str]:
    """Features that import each other in a circle, such as `["auth", "users", "auth"]`, or an empty list."""
    folder_graph = TopologicalSorter[str]()
    for path, source in sources.items():
        for name in imported_names(ast.parse(source)):
            module, *inner_names = name.split(".")
            if module == "app" and inner_names and inner_names[0] != _folder_of(path):
                # The importer goes last, so graphlib reports a circle in the order of the imports.
                folder_graph.add(inner_names[0], _folder_of(path))

    try:
        folder_graph.prepare()
    except CycleError as circle:
        return circle.args[1]
    return []


def _whole_app_problems(path: str, node: ast.Import) -> Iterator[str]:
    """`import app.auth.service` also makes `app.auth.passwords` usable, which no import would show."""
    for imported in node.names:
        module, *inner_names = imported.name.split(".")
        if module == "app" and imported.asname is None and _may_import(path, inner_names):
            package, _, file_name = imported.name.rpartition(".")
            yield f"line {node.lineno}: import {imported.name}: write `from {package} import {file_name}`"


def _may_import(path: str, inner_names: list[str]) -> bool:
    importer = _folder_of(path)
    imported, *file_and_names = inner_names or [""]

    if imported == "core" or (importer == "cli" and imported in {"cli", "main"}):
        return True
    if imported in OUTSIDE_FEATURES_IMPORTS or not file_and_names:
        return False
    return _importable_kinds(path, imported).issuperset(_imported_kinds(file_and_names))


def _advice(path: str, inner_names: list[str]) -> str:
    imported, *file_and_names = inner_names or [""]
    if not _is_feature_file(path) or imported in OUTSIDE_FEATURES_IMPORTS or not file_and_names:
        return ""

    importable_kinds = _importable_kinds(path, imported)
    for kind in _imported_kinds(file_and_names):
        if kind not in importable_kinds and kind in WHAT_TO_DO_INSTEAD:
            return f": {WHAT_TO_DO_INSTEAD[kind]}"
    return ""


def _importable_kinds(path: str, imported_feature: str) -> set[str]:
    importer = _folder_of(path)
    if not _is_feature_file(path):
        return OUTSIDE_FEATURES_IMPORTS.get(importer, set())

    kinds = FEATURE_FILE_IMPORTS[_file_kind(Path(path).stem)]
    return kinds if imported_feature == importer else kinds - ONLY_FROM_THE_SAME_FEATURE


def _imported_kinds(file_and_names: list[str]) -> list[str]:
    # `import *` could let anything in, so no table has it.
    if file_and_names[-1] == "*":
        return ["*"]
    # `engine.jobs` is both a helper and a jobs.py, and `from app.users.jobs import crud` both a jobs.py and a crud.py.
    first_name, *later_names = file_and_names
    return [_file_kind(first_name), *(name for name in later_names if name in FEATURE_FILE_IMPORTS)]


def _file_kind(file_name: str) -> str:
    return file_name if file_name in FEATURE_FILE_IMPORTS else "helper"


def _is_feature_file(path: str) -> bool:
    is_directly_in_app = path.count("/") == 1
    return not is_directly_in_app and _folder_of(path) not in OUTSIDE_FEATURES_IMPORTS


def _folder_of(path: str) -> str:
    """`users` for `app/users/service.py`, and `main` for `app/main.py`."""
    return Path(path).parts[1].removesuffix(".py")
