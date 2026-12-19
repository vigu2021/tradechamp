"""Error codes for users."""

from app.core.errors.codes import ErrorCode


class UserError(ErrorCode):
    EMAIL_TAKEN = ("email_taken", 409, "An account with this email already exists.")
