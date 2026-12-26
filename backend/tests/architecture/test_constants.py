import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "MAX_ROWS = 500", "annotated Final"),
        ("app/signals/service.py", "MAX_ROWS: int = 500", "annotated Final"),
        ("app/signals/service.py", "_MAX_ROWS: Final = 500", "no leading underscore"),
        ("app/signals/service.py", "MIN_PRICE, MAX_PRICE = 1, 10", "annotated Final"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "import typing\nMAX_ROWS: typing.Final = 500"),
        ("app/signals/service.py", "T = TypeVar('T')"),
        ("app/signals/service.py", "MAX_ROWS: Final[int] = 500"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
