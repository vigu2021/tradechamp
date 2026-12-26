import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.rules.switched_off_checks import skipped_tests


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "import os  # noqa: F401", "switches a check off"),
        ("app/signals/service.py", "import os  # needed later  # noqa: F401", "switches a check off"),
        ("app/signals/service.py", "# ruff: disable[F401]\nimport os", "switches a check off"),
        ("app/signals/service.py", "count = 'one'  # type: ignore[assignment]", "switches a check off"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


@pytest.mark.parametrize(
    "source",
    [
        "@pytest.mark.skip\ndef test_a(): ...",
        "@pytest.mark.skipif(True, reason='slow')\ndef test_a(): ...",
        "pytestmark = pytest.mark.xfail",
        "def test_a():\n    pytest.skip('later')",
        "from pytest import skip",
    ],
)
def test_every_way_to_skip_a_test_is_caught(source: str) -> None:
    assert skipped_tests(source) != []
