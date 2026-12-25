from collections.abc import Iterator
from typing import Final

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts
from starlette.types import Message

from app.auth.dependencies import get_current_user
from app.core.config import Settings
from app.main import MAX_REQUEST_BODY_BYTES, build_api, wrap_with_tracing
from tests.helpers import ORIGIN_HEADERS

pytestmark = pytest.mark.anyio

# The routes anyone may call without logging in. Adding one here is a security decision for the owner.
PUBLIC_ROUTES: Final = {"/health", "/auth/signup", "/auth/login", "/auth/logout"}


async def test_startup_and_shutdown_pass_through_every_layer(api: FastAPI) -> None:
    lifespan_events: Iterator[Message] = iter([{"type": "lifespan.startup"}, {"type": "lifespan.shutdown"}])
    sent_event_types: list[str] = []

    async def receive() -> Message:
        return next(lifespan_events)

    async def send(message: Message) -> None:
        sent_event_types.append(message["type"])

    app = wrap_with_tracing(api)
    await app({"type": "lifespan", "asgi": {"version": "3.0"}, "state": {}}, receive, send)

    assert sent_event_types == ["lifespan.startup.complete", "lifespan.shutdown.complete"]


async def test_a_body_over_the_limit_is_refused_before_it_is_parsed(client: httpx2.AsyncClient) -> None:
    oversized_body = b'{"email": "' + b"x" * MAX_REQUEST_BODY_BYTES + b'"}'

    response = await client.post("/auth/signup", content=oversized_body, headers={**ORIGIN_HEADERS, "Content-Type": "application/json"})

    assert response.status_code == 413
    assert response.headers["Content-Type"].startswith("text/plain")
    assert "X-Request-ID" in response.headers


async def test_operations_are_named_tag_then_function(settings: Settings) -> None:
    api = build_api(settings)
    function_names = {route.path: set[str | None]() for route in iter_route_contexts(api.routes)}
    for route in iter_route_contexts(api.routes):
        function_names[route.path].add(route.name)

    for path, path_item in api.openapi()["paths"].items():
        for operation in path_item.values():
            tag, function_name = operation["operationId"].rsplit("-", 1)
            assert tag == operation["tags"][0]
            assert function_name in function_names[path]


async def test_every_route_needs_a_login_unless_it_is_public(settings: Settings) -> None:
    assert _paths_without_a_login(build_api(settings)) == PUBLIC_ROUTES


async def test_a_route_without_a_login_is_noticed(api: FastAPI) -> None:
    assert "/_test/postgres" in _paths_without_a_login(api)


async def test_an_untagged_route_keeps_its_function_name(api: FastAPI) -> None:
    test_route_operation = api.openapi()["paths"]["/_test/postgres"]["get"]

    assert test_route_operation["operationId"] == "postgres_query"


def _paths_without_a_login(api: FastAPI) -> set[str | None]:
    documented_paths = api.openapi()["paths"]
    return {
        route.path for route in iter_route_contexts(api.routes) if route.path in documented_paths and not _checks_the_login(route.dependant)
    }


def _checks_the_login(dependant: Dependant) -> bool:
    return dependant.call is get_current_user or any(_checks_the_login(dependency) for dependency in dependant.dependencies)
