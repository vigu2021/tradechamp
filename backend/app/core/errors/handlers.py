"""Exception handlers that turn every error the API meets into the standard error response."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import psycopg
import psycopg.errors
import redis.exceptions
import sqlalchemy.exc
import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors.codes import AppError, CoreError
from app.core.errors.response import FieldError, error_response

log = structlog.get_logger()


CUSTOM_VALIDATOR_ERROR_TYPES: Final = frozenset({"value_error", "assertion_error"})
CUSTOM_VALIDATOR_MESSAGE: Final = "Invalid value."

STORES_BY_OUTAGE_EXCEPTION: Final[dict[type[Exception], str]] = {
    sqlalchemy.exc.OperationalError: "postgres",
    sqlalchemy.exc.TimeoutError: "postgres",
    redis.exceptions.ConnectionError: "valkey",
    redis.exceptions.TimeoutError: "valkey",
}

POSTGRES_OUTAGE_ERRORS: Final = (
    psycopg.errors.ConnectionException,
    psycopg.errors.SqlclientUnableToEstablishSqlconnection,
    psycopg.errors.ConnectionDoesNotExist,
    psycopg.errors.SqlserverRejectedEstablishmentOfSqlconnection,
    psycopg.errors.ConnectionFailure,
    psycopg.errors.TransactionResolutionUnknown,
    psycopg.errors.ProtocolViolation,
    psycopg.errors.TooManyConnections,
    psycopg.errors.AdminShutdown,
    psycopg.errors.CrashShutdown,
    psycopg.errors.CannotConnectNow,
)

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
    """Answer 503 when Postgres or Valkey can't be reached, logging which one but never the driver message.

    A Postgres error carrying any other SQLSTATE (a deadlock, a cancelled query) is a bug, not an outage,
    so it gets the 500 answer and is logged with its stack frames.
    """
    if _is_postgres_query_error(exception):
        return await _handle_unexpected_error(request, exception)
    log.warning("store_unavailable", store=_store_name(exception), exception_type=type(exception).__name__)
    return error_response(request.scope, CoreError.SERVICE_UNAVAILABLE)


async def _handle_unexpected_error(request: Request, exception: Exception) -> JSONResponse:
    """Log the exception (the logging setup keeps only its type and stack frames), then answer 500."""
    log.error("unhandled_exception", exc_info=exception)
    return error_response(request.scope, CoreError.INTERNAL_ERROR)


def _is_postgres_query_error(exception: Exception) -> bool:
    """An error Postgres answered with that isn't an outage, such as a deadlock or a cancelled query: a bug, not an outage.

    A refused connection has no SQLSTATE (Postgres never answered), so it stays an outage.
    """
    driver_error = getattr(exception, "orig", None)
    return (
        isinstance(driver_error, psycopg.Error)
        and driver_error.sqlstate is not None
        and not isinstance(driver_error, POSTGRES_OUTAGE_ERRORS)
    )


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
