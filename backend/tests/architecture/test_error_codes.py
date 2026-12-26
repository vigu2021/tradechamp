import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "class SignalError(ErrorCode): ...", "error codes go in"),
        ("app/signals/live/errors.py", "class LiveError(codes.ErrorCode): ...", "error codes go in"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(("path", "source"), [("app/signals/errors.py", "class SignalError(ErrorCode): ...")])
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
