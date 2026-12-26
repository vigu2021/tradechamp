import ast
import io
import re
import tokenize
from collections.abc import Iterator
from typing import Final

from tests.architecture.code_files import imported_names

SWITCHED_OFF_CHECK: Final = re.compile(
    r"#\s*(noqa|ruff:\s*(noqa|disable|ignore|file-ignore)|(type|ty|pyright|mypy):\s*ignore|pragma:\s*no|fmt:\s*(off|skip))", re.IGNORECASE
)
SKIPPED_TEST: Final = re.compile(r"pytest\.(mark\.)?(skip|skipif|xfail|importorskip)")


def switched_off_checks(source: str) -> Iterator[str]:
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and SWITCHED_OFF_CHECK.search(token.string):
            yield f"line {token.start[0]}: switches a check off"


def skipped_tests(source: str) -> list[str]:
    tree = ast.parse(source)
    used_names = {ast.unparse(node) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    return [f"{name}: a test is fixed, never skipped" for name in {*imported_names(tree), *used_names} if SKIPPED_TEST.fullmatch(name)]
