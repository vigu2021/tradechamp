"""Exception handlers that turn every error the API meets into the standard error response."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import redis.exceptions
import sqlalchemy.exc
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.db import is_postgres_unavailable, postgres_sqlstate
from app.core.errors.codes import AppError, CoreError
from app.core.errors.response import FieldError, error_response

log = structlog.get_logger()


CUSTOM_VALIDATOR_ERROR_TYPES: Final = frozenset({"value_error", "assertion_error"})
CUSTOM_VALIDATOR_MESSAGE: Final = "Invalid value."

CORE_ERRORS_BY_HTTP_STATUS: Final[dict[int, CoreError]] = {
    400: CoreError.BAD_REQUEST,
    404: CoreError.NOT_FOUND,
    405: CoreError.METHOD_NOT_ALLOWED,
}


def register_error_handlers(api: FastAPI) -> None:
    """Make every error the API returns use the standard error shape."""
    api.exception_handler(AppError)(_handle_app_error)
    api.exception_handler(RequestValidationError)(_handle_validation_error)
    api.exception_handler(StarletteHTTPException)(_handle_http_exception)
    api.exception_handler(sqlalchemy.exc.DBAPIError)(_handle_postgres_error)  # any error from the Postgres driver
    api.exception_handler(sqlalchemy.exc.TimeoutError)(_handle_postgres_error)  # every pooled connection busy
    api.exception_handler(redis.exceptions.ConnectionError)(_handle_valkey_outage)
    api.exception_handler(redis.exceptions.TimeoutError)(_handle_valkey_outage)
    api.exception_handler(Exception)(_handle_unexpected_error)


async def _handle_app_error(request: Request, app_error: AppError) -> JSONResponse:
    app_error_response = error_response(request.scope, app_error.error_code)
    if app_error.retry_after_seconds is not None:
        app_error_response.headers["Retry-After"] = str(app_error.retry_after_seconds)
    return app_error_response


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


async def _handle_postgres_error(request: Request, exception: Exception) -> JSONResponse:
    """Postgres can't serve the request right now (503: unreachable, or no free pooled connection), or answered with
    an error (500: a bug). `exception_type` in the log tells the two 503s apart: `OperationalError` or `TimeoutError`."""
    # Postgres couldn't be reached, or every pooled connection stayed busy.
    if is_postgres_unavailable(exception):
        log.warning("store_unavailable", store="postgres", exception_type=type(exception).__name__)
        return error_response(request.scope, CoreError.SERVICE_UNAVAILABLE)

    # Postgres answered with an error, such as a deadlock, a cancelled query or a broken constraint: a bug in how we use
    # it. Its SQLSTATE code says which (`40P01`, `57014`, `23505`).
    log.error("unhandled_exception", exc_info=exception, sqlstate=postgres_sqlstate(exception))
    return error_response(request.scope, CoreError.INTERNAL_ERROR)


async def _handle_valkey_outage(request: Request, exception: Exception) -> JSONResponse:
    """Valkey couldn't be reached or didn't answer in time: an outage, never treated as "logged out"."""
    log.warning("store_unavailable", store="valkey", exception_type=type(exception).__name__)
    return error_response(request.scope, CoreError.SERVICE_UNAVAILABLE)


async def _handle_unexpected_error(request: Request, exception: Exception) -> JSONResponse:
    """Log the exception (the logging setup keeps only its type, its causes' types and its stack frames), then answer 500."""
    log.error("unhandled_exception", exc_info=exception)
    return error_response(request.scope, CoreError.INTERNAL_ERROR)


def _field_name(location: Sequence[str | int]) -> str:
    """Turn a validation error location like `("body", "password")` into `"password"`."""
    field_path = ".".join(str(location_part) for location_part in location[1:])
    return field_path or str(location[0])


def _public_validation_message(validation_error: Mapping[str, Any]) -> str:
    """Pydantic's own messages never quote the input; a custom validator's message might, so it is replaced."""
    if validation_error["type"] in CUSTOM_VALIDATOR_ERROR_TYPES:
        return CUSTOM_VALIDATOR_MESSAGE
    return validation_error["msg"]
