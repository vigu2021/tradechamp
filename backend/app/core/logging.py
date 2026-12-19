"""Structured logging with structlog, and the tracing IDs every request's log lines carry."""

import logging
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

import psycopg
import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

from app.core.config import LogFormat, LogLevel

TRACING_STATE_KEY: Final = "tracing"

UVICORN_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")

RENDERERS: Final[dict[LogFormat, Callable[[], Processor]]] = {
    LogFormat.TEXT: structlog.dev.ConsoleRenderer,
    LogFormat.JSON: structlog.processors.JSONRenderer,
}


@dataclass(frozen=True)
class TracingIds:
    request_id: str
    correlation_id: str


def configure_logging(log_format: LogFormat, log_level: LogLevel) -> None:
    """Send structlog and standard-library logs (Uvicorn, SQLAlchemy) through one formatter to stderr.

    Any logged exception, from our code or a library, is reduced to its type, the types of its causes, its
    stack frames and, for a Postgres error, its SQLSTATE code: its message and local variables can hold
    passwords, emails or SQL values. Safe to call again: it replaces the previous setup.
    """
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _keep_only_exception_type_and_frames,
    ]
    structlog.configure(
        processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    stderr_handler = logging.StreamHandler()
    stderr_handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared_processors,
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, RENDERERS[log_format]()],
        )
    )
    root_logger = logging.getLogger()
    root_logger.handlers = [stderr_handler]
    root_logger.setLevel(log_level)
    for uvicorn_logger_name in UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(uvicorn_logger_name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
        uvicorn_logger.setLevel(logging.NOTSET)
    logging.getLogger("uvicorn.access").disabled = True


def _keep_only_exception_type_and_frames(_logger: WrappedLogger, _method_name: str, event_dict: EventDict) -> EventDict:
    exc_info = event_dict.pop("exc_info", None)
    if exc_info is True:
        exc_info = sys.exc_info()
    exception = exc_info[1] if isinstance(exc_info, tuple) else exc_info
    if not isinstance(exception, BaseException):
        return event_dict
    event_dict["exception_type"] = type(exception).__name__
    event_dict["exception_causes"] = _cause_types(exception)
    sqlstate = _postgres_sqlstate(exception)
    if sqlstate is not None:
        event_dict["sqlstate"] = sqlstate
    event_dict["stack_frames"] = [
        f"{frame.f_code.co_filename}:{line_number} in {frame.f_code.co_name}"
        for frame, line_number in traceback.walk_tb(exception.__traceback__)
    ]
    return event_dict


def _cause_types(exception: BaseException) -> list[str]:
    """The type names along the `raise ... from` chain, such as SQLAlchemy's error wrapping psycopg's."""
    cause_types: list[str] = []
    cause = exception.__cause__
    while cause is not None:
        cause_types.append(type(cause).__name__)
        cause = cause.__cause__
    return cause_types


def _postgres_sqlstate(exception: BaseException) -> str | None:
    """Postgres's five-character error code (`40P01` deadlock, `57014` cancelled), from the driver error SQLAlchemy wraps."""
    driver_error = getattr(exception, "orig", None)
    if isinstance(driver_error, psycopg.Error):
        return driver_error.sqlstate
    return None
