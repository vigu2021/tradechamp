import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "class SignalError(ErrorCode): ..."),
        ("app/signals/live/errors.py", "class LiveError(codes.ErrorCode): ..."),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


@pytest.mark.parametrize(("path", "source"), [("app/signals/errors.py", "class SignalError(ErrorCode): ...")])
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
