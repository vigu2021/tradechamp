import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Final

from tests.architecture.code_files import imported_names
from tests.architecture.rules.error_codes import ERROR_DISCOVERY_FILE

FILES_OTHER_FEATURES_MAY_IMPORT: Final = {"service", "jobs", "dependencies", "errors", "schemas", "types", "models"}
IMPORTLIB_MODULES_THAT_ONLY_READ: Final = ("importlib.resources", "importlib.metadata")


def import_problems(path: str, tree: ast.Module) -> Iterator[str]:
    importer = Path(path).parts[1].removesuffix(".py")
    for name in imported_names(tree):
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
