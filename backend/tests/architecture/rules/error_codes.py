import ast
import re
from collections.abc import Iterator
from typing import Final

ERROR_DISCOVERY_FILE: Final = "app/core/errors/codes.py"
DISCOVERED_ERRORS_FILE: Final = re.compile(r"app/\w+/errors\.py")


def error_code_problems(path: str, tree: ast.Module) -> Iterator[str]:
    if path == ERROR_DISCOVERY_FILE or DISCOVERED_ERRORS_FILE.fullmatch(path):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and any(ast.unparse(base).endswith("ErrorCode") for base in node.bases):
            yield f"{node.name}: error codes go in app/<feature>/errors.py, or the web never learns them"
