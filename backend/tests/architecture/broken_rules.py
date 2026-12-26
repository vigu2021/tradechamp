import ast

from tests.architecture.rules.constants import constant_problems
from tests.architecture.rules.database import database_problems
from tests.architecture.rules.error_codes import error_code_problems
from tests.architecture.rules.imports import import_problems
from tests.architecture.rules.log_calls import log_problems
from tests.architecture.rules.query_names import query_name_problems
from tests.architecture.rules.switched_off_checks import switched_off_checks
from tests.architecture.rules.times import time_problems


def broken_rules(path: str, source: str) -> list[str]:
    """Every rule `source` would break as the app file `path`."""
    tree = ast.parse(source)
    return [
        *import_problems(path, tree),
        *database_problems(path, tree),
        *query_name_problems(path, tree),
        *error_code_problems(path, tree),
        *log_problems(tree),
        *time_problems(path, tree),
        *constant_problems(tree),
        *switched_off_checks(source),
    ]
