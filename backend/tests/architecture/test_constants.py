import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "MAX_ROWS = 500"),
        ("app/signals/service.py", "MAX_ROWS: int = 500"),
        ("app/signals/service.py", "_MAX_ROWS: Final = 500"),
        ("app/signals/service.py", "MIN_PRICE, MAX_PRICE = 1, 10"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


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
