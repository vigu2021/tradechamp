"""Error codes and `AppError`, the exception code raises to answer with an error."""

import importlib
from enum import Enum
from pathlib import Path
from typing import Final

APP_FOLDER: Final = Path(__file__).resolve().parents[2]


class ErrorCode(Enum):
    """Base for error codes. Each feature subclasses it in its own `errors.py`.

    Members are `(code, http_status, default_message)`; `code` is the stable string clients branch on.
    """

    def __init__(self, code: str, http_status: int, default_message: str) -> None:
        self.code = code
        self.http_status = http_status
        self.default_message = default_message


class CoreError(ErrorCode):
    VALIDATION_ERROR = ("validation_error", 422, "Some fields are invalid.")
    BAD_REQUEST = ("bad_request", 400, "The request couldn't be read.")
    NOT_FOUND = ("not_found", 404, "Not found.")
    METHOD_NOT_ALLOWED = ("method_not_allowed", 405, "This method isn't allowed here.")
    ORIGIN_NOT_ALLOWED = ("origin_not_allowed", 403, "Request origin not allowed.")
    SERVICE_UNAVAILABLE = ("service_unavailable", 503, "A service we depend on is unavailable. Try again shortly.")
    HTTP_ERROR = ("http_error", 500, "Request failed.")
    INTERNAL_ERROR = ("internal_error", 500, "Something went wrong.")


class AppError(Exception):
    """The one exception the app raises on purpose. Handlers turn it into the error shape, and send
    `retry_after_seconds`, if given, as the `Retry-After` header."""

    def __init__(self, error_code: ErrorCode, *, retry_after_seconds: int | None = None) -> None:
        self.error_code = error_code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(error_code.code)


def all_error_codes() -> list[str]:
    """Every code the API can answer with, sorted, duplicates kept so the uniqueness test can catch them.

    Features are found by convention, `app/<feature>/errors.py`, and imported here rather than at the top of
    this module, which each of them imports. So a fresh process gets every feature's codes without importing any
    feature first. `response.py` calls this while it loads, so a feature's `errors.py` (and its `__init__.py`)
    must import nothing but this module.
    """
    for errors_file in APP_FOLDER.glob("*/errors.py"):
        importlib.import_module(f"app.{errors_file.parent.name}.errors")
    return sorted(member.code for error_enum in ErrorCode.__subclasses__() for member in error_enum.__members__.values())
