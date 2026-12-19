"""Error codes for auth."""

from app.core.errors.codes import ErrorCode


class AuthError(ErrorCode):
    INVALID_CREDENTIALS = ("invalid_credentials", 401, "Invalid email or password.")
    NOT_AUTHENTICATED = ("not_authenticated", 401, "Please log in.")
    FORBIDDEN = ("forbidden", 403, "You don't have access to this.")
    TOO_MANY_ATTEMPTS = ("too_many_attempts", 429, "Too many attempts, try again later.")
