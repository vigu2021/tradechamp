"""The structure rules in `backend/CLAUDE.md`, checked on the code itself.

Every file is found by searching the folders, so a new feature is covered without adding it anywhere.
"""

import ast

import pytest

from tests.architecture.broken_rules import broken_rules
from tests.architecture.code_files import APP_FILES, BACKEND_FOLDER, TEST_FILES
from tests.architecture.rules.constants import constant_problems
from tests.architecture.rules.switched_off_checks import skipped_tests, switched_off_checks


@pytest.mark.parametrize("path", APP_FILES)
def test_the_app_follows_the_structure_rules(path: str) -> None:
    assert broken_rules(path, (BACKEND_FOLDER / path).read_text()) == []


@pytest.mark.parametrize("path", TEST_FILES)
def test_the_tests_follow_the_rules_for_constants_and_checks(path: str) -> None:
    source = (BACKEND_FOLDER / path).read_text()

    assert [*constant_problems(ast.parse(source)), *switched_off_checks(source)] == []


@pytest.mark.parametrize("path", TEST_FILES)
def test_no_test_is_skipped(path: str) -> None:
    assert skipped_tests((BACKEND_FOLDER / path).read_text()) == []
