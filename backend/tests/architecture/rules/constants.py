import ast
import re
from collections.abc import Iterator
from typing import Final

CONSTANT_NAME: Final = re.compile(r"_?[A-Z][A-Z0-9]+(_[A-Z0-9]+)*")
FINAL_ANNOTATION: Final = re.compile(r"(typing\.)?Final\b")


def constant_problems(tree: ast.Module) -> Iterator[str]:
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            names = [node.id for target in statement.targets for node in ast.walk(target) if isinstance(node, ast.Name)]
            is_final = False
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            names = [statement.target.id]
            is_final = FINAL_ANNOTATION.match(ast.unparse(statement.annotation)) is not None
        else:
            continue

        for name in filter(CONSTANT_NAME.fullmatch, names):
            if not is_final:
                yield f"{name}: a constant is annotated Final"
            if name.startswith("_"):
                yield f"{name}: a constant has no leading underscore"
