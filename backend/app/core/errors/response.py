"""The one JSON shape every API error uses: `error_response` builds it, `error_responses` documents it."""

from collections import defaultdict
from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import Scope

from app.core.errors.codes import ErrorCode, all_error_codes
from app.core.logging import TRACING_STATE_KEY, TracingIds


class FieldError(BaseModel):
    field: str
    message: str


class ErrorDetail(BaseModel):
    """`code` is a plain string on the wire; the schema lists every code, so the web's generated types know them all."""

    code: str = Field(json_schema_extra={"enum": [*sorted(set(all_error_codes()))]})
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


def error_responses(*error_codes: ErrorCode) -> dict[int | str, dict[str, Any]]:
    """The errors a route can answer, for its `responses=`: each status shows `ErrorBody` and lists its codes.

    Listing 422 here replaces FastAPI's own validation error shape, which the API never sends.
    """
    codes_by_status: defaultdict[int, list[ErrorCode]] = defaultdict(list)
    for error_code in error_codes:
        codes_by_status[error_code.http_status].append(error_code)
    return {
        http_status: {"model": ErrorBody, "description": " ".join(f"`{code.code}`: {code.default_message}" for code in status_codes)}
        for http_status, status_codes in codes_by_status.items()
    }
