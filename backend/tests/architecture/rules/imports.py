import ast
from collections import defaultdict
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

    importer = _folder_of(path)
    own_crud = f"app.{importer}.crud" if "crud" in _importable_kinds(path, importer) else None
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "crud" and ast.unparse(node) != own_crud:
            yield f"line {node.lineno}: reaches a crud.py through another module"
        if isinstance(node, ast.Name) and node.id == "__import__":
            yield f"line {node.lineno}: __import__ hides what is imported"


def feature_circle(sources: dict[str, str]) -> list[str]:
    """Features that import each other in a circle, such as `["auth", "users", "auth"]`, or an empty list."""
    imported_folders: defaultdict[str, set[str]] = defaultdict(set)
    for path, source in sources.items():
        for name in imported_names(ast.parse(source)):
            module, *inner_names = name.split(".")
            if module == "app" and inner_names and inner_names[0] != _folder_of(path):
                imported_folders[_folder_of(path)].add(inner_names[0])

    try:
        TopologicalSorter(imported_folders).prepare()
    except CycleError as circle:
        # graphlib lists an imported folder before the one that imports it.
        return circle.args[1][::-1]
    return []


def _may_import(path: str, inner_names: list[str]) -> bool:
    importer = _folder_of(path)
    imported, *file_and_names = inner_names or [""]

    if imported == "core" or (importer == "cli" and imported in {"cli", "main"}):
        return True
    return bool(file_and_names) and _imported_kind(file_and_names) in _importable_kinds(path, imported)


def _advice(path: str, inner_names: list[str]) -> str:
    is_between_feature_files = _folder_of(path) not in OUTSIDE_FEATURES_IMPORTS and inner_names[1:]
    advice = WHAT_TO_DO_INSTEAD.get(_imported_kind(inner_names[1:])) if is_between_feature_files else None
    return "" if advice is None else f": {advice}"


def _importable_kinds(path: str, imported_feature: str) -> set[str]:
    importer = _folder_of(path)
    if importer in OUTSIDE_FEATURES_IMPORTS:
        return OUTSIDE_FEATURES_IMPORTS[importer]

    kinds = FEATURE_FILE_IMPORTS[_file_kind(Path(path).stem)]
    return kinds if imported_feature == importer else kinds - ONLY_FROM_THE_SAME_FEATURE


def _imported_kind(file_and_names: list[str]) -> str:
    # `from app.users.service import crud` and `import *` let a crud.py in through another file. No table has a "*".
    if file_and_names[-1] in {"crud", "*"}:
        return file_and_names[-1]
    return _file_kind(file_and_names[0])


def _file_kind(file_name: str) -> str:
    return file_name if file_name in FEATURE_FILE_IMPORTS else "helper"


def _folder_of(path: str) -> str:
    """`users` for `app/users/service.py`, and `main` for `app/main.py`."""
    return Path(path).parts[1].removesuffix(".py")
