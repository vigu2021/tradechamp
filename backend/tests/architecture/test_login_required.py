from typing import Final

import pytest
from fastapi import FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIWebSocketRoute, RouteContext, iter_route_contexts

from app.auth.dependencies import get_current_user
from app.core.config import Settings
from app.main import build_api

pytestmark = pytest.mark.anyio

# The routes anyone may call without logging in. Adding one here is a security decision for the owner.
PUBLIC_ROUTES: Final = {"/health", "/auth/signup", "/auth/login", "/auth/logout"}


async def test_every_route_needs_a_login_unless_it_is_public(settings: Settings) -> None:
    assert _paths_without_a_login(build_api(settings)) == PUBLIC_ROUTES


async def test_a_route_without_a_login_is_noticed(api: FastAPI) -> None:
    assert "/_test/postgres" in _paths_without_a_login(api)


async def test_a_websocket_without_a_login_is_noticed(api: FastAPI) -> None:
    assert "/_test/websocket" in _paths_without_a_login(api)


def _paths_without_a_login(api: FastAPI) -> set[str | None]:
    documented_paths = api.openapi()["paths"]
    return {
        route.path
        for route in iter_route_contexts(api.routes)
        if (route.path in documented_paths or _is_websocket(route)) and not _checks_the_login(route.dependant)
    }


def _is_websocket(route: RouteContext) -> bool:
    """The API docs leave them out."""
    return isinstance(route.original_route, APIWebSocketRoute)


def _checks_the_login(dependant: Dependant) -> bool:
    return dependant.call is get_current_user or any(_checks_the_login(dependency) for dependency in dependant.dependencies)
