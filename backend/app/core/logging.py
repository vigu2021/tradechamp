"""Structured logging with structlog, and the tracing IDs every request's log lines carry."""

import logging
import re
import sys
import traceback
from collections.abc import Callable, Mapping
from dataclasses import dataclass, is_dataclass
from numbers import Number
from typing import Final

import structlog
from pydantic import BaseModel
from structlog.typing import EventDict, Processor, WrappedLogger

from app.core.config import LogFormat, LogLevel

TRACING_STATE_KEY: Final = "tracing"

HIDDEN_VALUE: Final = "[hidden]"
PRIVATE_FIELD_NAME: Final = re.compile(
    r"(^|_)(password|passwd|pwd|passphrase|token|jwt|cookie|email|secret|authorization|credential|signature|webhook|body"
    r"|(api|private|listen)_?key)s?(_|$)|(^|_)(key|session_id|dsn|(database|valkey)_url)$"
)
# Unlike a count, such as `emails_queued` or `token_count`, whose name says what is counted.
PRIVATE_NUMBER_NAME: Final = re.compile(r"(^|_)(password|passwd|pwd|passphrase|token|secret|credential|signature|key|session_id)$")
MAX_NESTING_IN_A_LOG_FIELD: Final = 5
WORD_START_IN_CAMEL_CASE: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

UVICORN_LOGGERS: Final = ("uvicorn", "uvicorn.error", "uvicorn.access")
# At DEBUG they log every websocket's headers and messages, login cookie included.
WEBSOCKET_LOGGERS: Final = ("uvicorn.error", "websockets")
# They log full URLs, which can hold private data.
HTTP_CLIENT_LOGGERS: Final = ("httpx2", "httpcore2")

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

    Any logged exception, from our code or a library, is reduced to its type, the types of its causes and its
    stack frames: its message and local variables can hold passwords, emails or SQL values. A field named like
    private data shows `[hidden]`; text inside another field, or inside a library's own message, can't be checked. Safe to call again: it replaces the previous setup.
    """
    shared_processors: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _keep_only_exception_type_and_frames,
        _hide_private_fields,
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
    for websocket_logger_name in WEBSOCKET_LOGGERS:
        logging.getLogger(websocket_logger_name).setLevel(logging.INFO if log_level == "DEBUG" else logging.NOTSET)
    for http_client_logger_name in HTTP_CLIENT_LOGGERS:
        logging.getLogger(http_client_logger_name).setLevel(logging.WARNING)


def _keep_only_exception_type_and_frames(_logger: WrappedLogger, _method_name: str, event_dict: EventDict) -> EventDict:
    exc_info = event_dict.pop("exc_info", None)
    if exc_info is True:
        exc_info = sys.exc_info()
    exception = exc_info[1] if isinstance(exc_info, tuple) else exc_info
    if not isinstance(exception, BaseException):
        return event_dict
    event_dict["exception_type"] = type(exception).__name__
    event_dict["exception_causes"] = _cause_types(exception)
    event_dict["stack_frames"] = [
        f"{frame.f_code.co_filename}:{line_number} in {frame.f_code.co_name}"
        for frame, line_number in traceback.walk_tb(exception.__traceback__)
    ]
    return event_dict


def _cause_types(exception: BaseException) -> list[str]:
    """The type names along the `raise ... from` chain, such as SQLAlchemy's error wrapping psycopg's.

    Stops at the first exception already seen, so a chain that points back at itself can't loop forever.
    """
    cause_types: list[str] = []
    seen_exception_ids = {id(exception)}
    cause = exception.__cause__
    while cause is not None and id(cause) not in seen_exception_ids:
        seen_exception_ids.add(id(cause))
        cause_types.append(type(cause).__name__)
        cause = cause.__cause__
    return cause_types


def _hide_private_fields(_logger: WrappedLogger, _method_name: str, event_dict: EventDict) -> EventDict:
    for field, value in event_dict.items():
        event_dict[field] = _without_private_data(field, value)
    return event_dict


def _without_private_data(field: str, value: object, depth: int = 0) -> object:
    field_name = WORD_START_IN_CAMEL_CASE.sub("_", field).replace("-", "_").lower()
    private_name = PRIVATE_NUMBER_NAME if value is None or isinstance(value, Number) else PRIVATE_FIELD_NAME
    if private_name.search(field_name):
        return HIDDEN_VALUE

    # Printing a whole object would show its fields, such as a signup request's password.
    is_whole_object = isinstance(value, BaseModel) or is_dataclass(value) or hasattr(value, "_fields")
    # A value that contains itself would otherwise never end.
    if is_whole_object or depth > MAX_NESTING_IN_A_LOG_FIELD:
        return HIDDEN_VALUE

    if isinstance(value, Mapping):
        return {key: _without_private_data(str(key), nested_value, depth + 1) for key, nested_value in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_without_private_data("", nested_value, depth + 1) for nested_value in value]
    return value
