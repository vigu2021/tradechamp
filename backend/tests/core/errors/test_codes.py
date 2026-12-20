from app.auth.errors import AuthError
from app.core.errors.codes import CoreError, all_error_codes
from app.users.errors import UserError


def test_error_codes_are_unique_across_features() -> None:
    codes = all_error_codes()

    assert len(codes) == len(set(codes))


def test_every_feature_s_codes_are_found() -> None:
    codes = set(all_error_codes())

    for error_enum in (CoreError, AuthError, UserError):
        assert {member.code for member in error_enum} <= codes
