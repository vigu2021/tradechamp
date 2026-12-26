import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Final

BACKEND_FOLDER: Final = Path(__file__).parents[2]
APP_FILES: Final = [path.relative_to(BACKEND_FOLDER).as_posix() for path in sorted((BACKEND_FOLDER / "app").rglob("*.py"))]
TEST_FILES: Final = [path.relative_to(BACKEND_FOLDER).as_posix() for path in sorted((BACKEND_FOLDER / "tests").rglob("*.py"))]


def imported_names(tree: ast.Module) -> Iterator[str]:
    """Full dotted names: `from app.users import crud` gives `app.users.crud`. A relative import starts with a dot."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            yield from (f"{'.' * node.level}{node.module or ''}.{alias.name}" for alias in node.names)
