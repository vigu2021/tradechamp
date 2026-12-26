import ast
import re
from collections.abc import Iterator
from typing import Final

LOGGER: Final = re.compile(r"(^|[._])(log|logger)(\.|$)|get_logger\(")
LOG_METHODS: Final = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "msg"}
EVENT_NAME: Final = re.compile(r"[a-z][a-z0-9]*(_[a-z0-9]+)*")


def log_problems(tree: ast.Module) -> Iterator[str]:
    exceptions = {node.name for node in ast.walk(tree) if isinstance(node, ast.ExceptHandler) and node.name}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and LOGGER.search(ast.unparse(node.func.value))):
            continue
        if node.func.attr not in LOG_METHODS and node.func.attr.removeprefix("a") not in LOG_METHODS:
            continue

        for field in node.keywords:
            if field.arg != "exc_info" and _holds_an_exceptions_text(field.value, exceptions):
                yield f"line {node.lineno}: {field.arg} can hold private data from the exception's text, use exc_info"

        match node.args:
            case [ast.Constant(value=str(event))] if EVENT_NAME.fullmatch(event):
                continue
            case _:
                yield f"line {node.lineno}: a log event is one fixed snake_case name, the rest are keyword fields"


def _holds_an_exceptions_text(value: ast.expr, exceptions: set[str]) -> bool:
    """`type(error)` is the one safe use: its text and attributes can hold a URL, an email or SQL values."""
    if isinstance(value, ast.Name):
        return value.id in exceptions
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "type":
        return False
    return any(_holds_an_exceptions_text(child, exceptions) for child in ast.iter_child_nodes(value) if isinstance(child, ast.expr))
