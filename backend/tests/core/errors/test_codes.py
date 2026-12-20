from typing import Final

from app.auth.errors import AuthError
from app.core.errors.codes import CoreError, all_error_codes
from app.users.errors import UserError

WEB_UNKNOWN_CODE: Final = "unknown"


def test_error_codes_are_unique_across_features() -> None:
    codes = all_error_codes()

    assert len(codes) == len(set(codes))


def test_every_feature_s_codes_are_found() -> None:
    codes = set(all_error_codes())

    for error_enum in (CoreError, AuthError, UserError):
        assert {member.code for member in error_enum} <= codes


def test_no_code_is_the_one_the_web_reserves_for_codes_it_does_not_know() -> None:
    assert WEB_UNKNOWN_CODE not in all_error_codes()
