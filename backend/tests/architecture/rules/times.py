import ast
from collections.abc import Iterator
from typing import Final

UTC_DATE_TIME_FILE: Final = "app/core/time.py"


def time_problems(path: str, tree: ast.Module) -> Iterator[str]:
    if path == UTC_DATE_TIME_FILE:
        return

    datetime_names = _names_of_datetime(tree)
    for annotation in _annotations(tree):
        if any(ast.unparse(node) in datetime_names for node in ast.walk(annotation)):
            yield f"line {annotation.lineno}: the type of a time is UtcDateTime, never datetime"

    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name == "UtcDateTime" and node.asname:
            yield f"line {node.lineno}: UtcDateTime keeps its name, so it can be recognised"
        if isinstance(node, ast.Call):
            yield from _time_call_problems(node)


def _time_call_problems(call: ast.Call) -> Iterator[str]:
    """ty doesn't notice a changed time zone: to it, the result is still a `UtcDateTime`."""
    function_name = ast.unparse(call.func).split(".")[-1]
    if function_name == "UtcDateTime" or (function_name == "cast" and "UtcDateTime" in ast.unparse(call.args[0])):
        yield f"line {call.lineno}: this checks nothing, use to_utc"
    if function_name == "astimezone" or (function_name == "replace" and any(field.arg == "tzinfo" for field in call.keywords)):
        yield f"line {call.lineno}: only to_utc changes a time zone"


def _names_of_datetime(tree: ast.Module) -> set[str]:
    """What this file calls `datetime.datetime`, which depends on how it was imported."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {f"{alias.asname or alias.name}.datetime" for alias in node.names if alias.name == "datetime"}
        if isinstance(node, ast.ImportFrom) and node.module == "datetime":
            names |= {alias.asname or alias.name for alias in node.names if alias.name == "datetime"}
    return names


def _annotations(tree: ast.Module) -> Iterator[ast.expr]:
    for node in ast.walk(tree):
        if isinstance(node, ast.arg | ast.AnnAssign) and node.annotation:
            yield node.annotation
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.returns:
            yield node.returns
        if isinstance(node, ast.TypeAlias):
            yield node.value
