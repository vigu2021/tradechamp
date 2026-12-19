"""One error shape for every API error: error codes, `AppError`, and the handlers that build responses."""

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import Any

import redis.exceptions
import sqlalchemy.exc
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.core.logging import TRACING_STATE_KEY, TracingIds

log = structlog.get_logger()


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
    """The one exception the app raises on purpose. Handlers turn it into the error shape."""

    def __init__(self, error_code: ErrorCode) -> None:
        self.error_code = error_code
        super().__init__(error_code.code)


class FieldError(BaseModel):
    field: str
    message: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None
    correlation_id: str | None
    fields: list[FieldError] | None = None


class ErrorBody(BaseModel):
    error: ErrorDetail


def error_response(scope: Scope, error_code: ErrorCode, *, field_errors: list[FieldError] | None = None) -> JSONResponse:
    """Build the standard error response, filling in the request's tracing IDs."""
    tracing_ids: TracingIds | None = scope.get("state", {}).get(TRACING_STATE_KEY)
    error_body = ErrorBody(
        error=ErrorDetail(
            code=error_code.code,
            message=error_code.default_message,
            request_id=tracing_ids.request_id if tracing_ids else None,
            correlation_id=tracing_ids.correlation_id if tracing_ids else None,
            fields=field_errors,
        )
    )
    return JSONResponse(error_body.model_dump(exclude_none=True), status_code=error_code.http_status)


CUSTOM_VALIDATOR_ERROR_TYPES = frozenset({"value_error", "assertion_error"})
CUSTOM_VALIDATOR_MESSAGE = "Invalid value."

STORES_BY_OUTAGE_EXCEPTION: dict[type[Exception], str] = {
    sqlalchemy.exc.OperationalError: "postgres",
    sqlalchemy.exc.TimeoutError: "postgres",
    redis.exceptions.ConnectionError: "valkey",
    redis.exceptions.TimeoutError: "valkey",
}

CORE_ERRORS_BY_HTTP_STATUS: dict[int, CoreError] = {400: CoreError.BAD_REQUEST, 404: CoreError.NOT_FOUND, 405: CoreError.METHOD_NOT_ALLOWED}


def register_error_handlers(api: FastAPI) -> None:
    """Make every error the API returns use the standard error shape."""
    api.exception_handler(AppError)(_handle_app_error)
    api.exception_handler(RequestValidationError)(_handle_validation_error)
    api.exception_handler(StarletteHTTPException)(_handle_http_exception)
    for outage_exception in STORES_BY_OUTAGE_EXCEPTION:
        api.exception_handler(outage_exception)(_handle_store_outage)
    api.exception_handler(Exception)(_handle_unexpected_error)


async def _handle_app_error(request: Request, app_error: AppError) -> JSONResponse:
    return error_response(request.scope, app_error.error_code)


async def _handle_validation_error(request: Request, validation_exception: RequestValidationError) -> JSONResponse:
    validation_errors = validation_exception.errors()
    is_malformed_json = any(validation_error["type"] == "json_invalid" for validation_error in validation_errors)
    if is_malformed_json:
        return error_response(request.scope, CoreError.BAD_REQUEST)
    field_errors = [
        FieldError(field=_field_name(validation_error["loc"]), message=_public_validation_message(validation_error))
        for validation_error in validation_errors
    ]
    return error_response(request.scope, CoreError.VALIDATION_ERROR, field_errors=field_errors)


async def _handle_http_exception(request: Request, http_exception: StarletteHTTPException) -> JSONResponse:
    error_code = CORE_ERRORS_BY_HTTP_STATUS.get(http_exception.status_code, CoreError.HTTP_ERROR)
    http_error_response = error_response(request.scope, error_code)
    http_error_response.status_code = http_exception.status_code
    http_error_response.headers.update(http_exception.headers or {})
    return http_error_response


async def _handle_store_outage(request: Request, exception: Exception) -> JSONResponse:
    """Answer 503 when Postgres or Valkey can't be reached, logging which one but never the driver message."""
    log.warning("store_unavailable", store=_store_name(exception), exception_type=type(exception).__name__)
    return error_response(request.scope, CoreError.SERVICE_UNAVAILABLE)


async def _handle_unexpected_error(request: Request, exception: Exception) -> JSONResponse:
    """Log the exception (the logging setup keeps only its type and stack frames), then answer 500."""
    log.error("unhandled_exception", exc_info=exception)
    return error_response(request.scope, CoreError.INTERNAL_ERROR)


def _store_name(exception: Exception) -> str:
    return next(store for outage_exception, store in STORES_BY_OUTAGE_EXCEPTION.items() if isinstance(exception, outage_exception))


def _field_name(location: Sequence[str | int]) -> str:
    """Turn a validation error location like `("body", "password")` into `"password"`."""
    field_path = ".".join(str(location_part) for location_part in location[1:])
    return field_path or str(location[0])


def _public_validation_message(validation_error: Mapping[str, Any]) -> str:
    """Pydantic's own messages never quote the input; a custom validator's message might, so it is replaced."""
    if validation_error["type"] in CUSTOM_VALIDATOR_ERROR_TYPES:
        return CUSTOM_VALIDATOR_MESSAGE
    return validation_error["msg"]
