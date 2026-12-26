import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.rules.switched_off_checks import skipped_tests


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "import os  # noqa: F401"),
        ("app/signals/service.py", "import os  # needed later  # noqa: F401"),
        ("app/signals/service.py", "# ruff: disable[F401]\nimport os"),
        ("app/signals/service.py", "count = 'one'  # type: ignore[assignment]"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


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
