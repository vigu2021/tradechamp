"""ASGI layers around the FastAPI app: tracing IDs with the access log line, and the Origin check."""

import re
import time
import uuid
from http import HTTPStatus

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import CoreError, error_response
from app.core.logging import TRACING_STATE_KEY, TracingIds

REQUEST_ID_HEADER = "X-Request-ID"
CORRELATION_ID_HEADER = "X-Correlation-ID"
TRACING_ID_PATTERN = re.compile(r"[A-Za-z0-9-]{1,64}")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
UNMATCHED_ROUTE = "<unmatched>"

log = structlog.get_logger()


class TracingMiddleware:
    """Gives each request a request ID and a correlation ID, and writes one access line per request.

    The IDs are bound to every log line of the request, stored in the request scope for error bodies,
    and added to the response headers. It is a plain ASGI wrapper placed outside FastAPI, so it also
    sees FastAPI's 500 responses (an ordinary FastAPI middleware loses them). The access line logs the
    route template (`/users/{user_id}`), never the raw path, which could hold an email or a token.

    FastAPI re-raises an unexpected exception after answering it with a 500; that exception was already
    logged by the error handler, so it is not raised again here. Any other exception is re-raised for
    the server to handle.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        tracing_ids = _tracing_ids_for(Headers(scope=scope))
        scope.setdefault("state", {})[TRACING_STATE_KEY] = tracing_ids
        structlog.contextvars.bind_contextvars(
            request_id=tracing_ids.request_id,
            correlation_id=tracing_ids.correlation_id,
        )
        response_tracker = _ResponseTracker(send, tracing_ids)
        started_at = time.perf_counter()
        try:
            await self.app(scope, receive, response_tracker.send)
        except Exception:
            if response_tracker.status != HTTPStatus.INTERNAL_SERVER_ERROR:
                raise
        finally:
            log.info(
                "request",
                method=scope["method"],
                route=getattr(scope.get("route"), "path", UNMATCHED_ROUTE),
                status=response_tracker.status,
                duration_ms=round((time.perf_counter() - started_at) * 1000, 1),
            )
            structlog.contextvars.clear_contextvars()


class OriginCheckMiddleware:
    """Rejects state-changing requests unless their `Origin` header is exactly the web app's origin.

    This is the CSRF protection: a page on another site can't make the browser send such a request
    with our cookie. Missing and `null` origins are rejected too.
    """

    def __init__(self, app: ASGIApp, allowed_origin: str) -> None:
        self.app = app
        self.allowed_origin = allowed_origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and Headers(scope=scope).get("origin") != self.allowed_origin
        ):
            await error_response(scope, CoreError.ORIGIN_NOT_ALLOWED)(
                scope, receive, send
            )
            return
        await self.app(scope, receive, send)


class _ResponseTracker:
    """Wraps `send` to record the response status and add the tracing headers."""

    def __init__(self, send: Send, tracing_ids: TracingIds) -> None:
        self._send = send
        self._tracing_ids = tracing_ids
        self.status: int | None = None

    async def send(self, message: Message) -> None:
        is_response_start = message["type"] == "http.response.start"
        if is_response_start:
            response_headers = MutableHeaders(scope=message)
            response_headers.append(REQUEST_ID_HEADER, self._tracing_ids.request_id)
            response_headers.append(
                CORRELATION_ID_HEADER, self._tracing_ids.correlation_id
            )
        await self._send(message)
        if is_response_start:
            self.status = message["status"]


def _tracing_ids_for(request_headers: Headers) -> TracingIds:
    """Make a new request ID; reuse the caller's correlation ID if it is well-formed, else the request ID."""
    request_id = uuid.uuid4().hex
    incoming_correlation_id = request_headers.get(CORRELATION_ID_HEADER) or ""
    is_valid = TRACING_ID_PATTERN.fullmatch(incoming_correlation_id) is not None
    correlation_id = incoming_correlation_id if is_valid else request_id
    return TracingIds(request_id=request_id, correlation_id=correlation_id)
