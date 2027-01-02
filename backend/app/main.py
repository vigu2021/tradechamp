"""The Tradechamp API. Uvicorn serves `create_app()`: the FastAPI app (`build_api`) plus its outer layers."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from functools import partial
from typing import Any, Final

from anyio import create_task_group
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.types import ASGIApp

from app.auth.router import router as auth_router
from app.chart.router import router as chart_router
from app.core.channel_listener import ChannelListener
from app.core.config import Settings, get_settings
from app.core.db import create_database_session_factory, open_database_engine
from app.core.errors.codes import CoreError
from app.core.errors.handlers import register_error_handlers
from app.core.errors.response import documented_errors
from app.core.logging import configure_logging
from app.core.middleware import OriginCheckMiddleware, TracingMiddleware
from app.core.valkey import create_valkey_client
from app.health.router import router as health_router
from app.instruments.router import router as instruments_router

MAX_REQUEST_BODY_BYTES: Final = 64 * 1024
BODY_TOO_LARGE_RESPONSE: Final[dict[str, Any]] = {
    "description": "The body is over the size limit. Plain text, sent before the app reads the body.",
    "content": {"text/plain": {"schema": {"type": "string"}}},
}
API_WIDE_RESPONSES: Final = {**documented_errors(CoreError.BAD_REQUEST, CoreError.INTERNAL_ERROR), 413: BODY_TOO_LARGE_RESPONSE}


def create_app() -> ASGIApp:
    """Build the app Uvicorn serves: `uvicorn app.main:create_app --factory`.

    Settings are read and logging set up only here, when the server starts, so importing this
    module (as the tests do) needs no `.env`. Raises a validation error if a setting is missing.
    """
    settings = get_settings()
    configure_logging(settings.log_format, settings.log_level)
    api = build_api(settings)
    return wrap_with_tracing(api)


def build_api(settings: Settings) -> FastAPI:
    """Create the FastAPI app with its stores, Origin check, error handlers and routers.

    The Postgres engine and Valkey client are created when the server starts (opening no connection until
    first used) and closed when it stops, and the channel listener runs as long. Request bodies over
    `MAX_REQUEST_BODY_BYTES` are refused (413) before they are parsed; a route that needs more sets its own
    limit. The schema documents the answers any route can give (`API_WIDE_RESPONSES`).
    """
    api = FastAPI(
        title="Tradechamp",
        lifespan=partial(_open_and_close_stores, settings=settings),
        max_body_size=MAX_REQUEST_BODY_BYTES,
        responses=API_WIDE_RESPONSES,
        generate_unique_id_function=_operation_id,
    )
    api.state.settings = settings
    api.add_middleware(OriginCheckMiddleware, allowed_origin=settings.web_origin)
    register_error_handlers(api)
    api.include_router(health_router)
    api.include_router(auth_router)
    api.include_router(chart_router)
    api.include_router(instruments_router)
    return api


def wrap_with_tracing(api: FastAPI) -> ASGIApp:
    """Wrap the whole API with tracing, so every response gets IDs and an access line.

    FastAPI handles unexpected exceptions in its own outermost layer, which `add_middleware` layers never see.
    Wrapping from outside makes those 500s traced too.
    """
    return TracingMiddleware(api)


@asynccontextmanager
async def _open_and_close_stores(api: FastAPI, *, settings: Settings) -> AsyncGenerator[None]:
    async with open_database_engine(settings.database_url) as database_engine, create_valkey_client(settings.valkey_url) as valkey_client:
        api.state.database_engine = database_engine
        api.state.database_session_factory = create_database_session_factory(database_engine)
        api.state.valkey_client = valkey_client
        api.state.channel_listener = ChannelListener(valkey_client)
        async with create_task_group() as task_group:
            task_group.start_soon(api.state.channel_listener.run)
            yield
            task_group.cancel_scope.cancel()


def _operation_id(route: APIRoute) -> str:
    """`<tag>-<function name>` (`auth-signup`), the name the schema, `/docs` and the web's generated operation
    types use. A route without a tag, such as the tests' own, keeps its function name."""
    if not route.tags:
        return route.name
    return f"{route.tags[0]}-{route.name}"
