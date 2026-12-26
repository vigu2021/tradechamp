import anyio
import httpx2
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from app.health import router as health_router
from tests.support.helpers import UNREACHABLE_DATABASE_URL, UNREACHABLE_VALKEY_URL, OpenClient

pytestmark = pytest.mark.anyio


async def test_health_reports_both_stores_ok(client: httpx2.AsyncClient) -> None:
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "postgres": "ok", "valkey": "ok"}


@pytest.mark.parametrize(
    ("setting_overrides", "expected_report"),
    [
        ({"database_url": UNREACHABLE_DATABASE_URL}, {"status": "degraded", "postgres": "down", "valkey": "ok"}),
        ({"valkey_url": UNREACHABLE_VALKEY_URL}, {"status": "degraded", "postgres": "ok", "valkey": "down"}),
    ],
    ids=["postgres-down", "valkey-down"],
)
async def test_health_marks_an_unreachable_store_down(
    open_client_with: OpenClient, setting_overrides: dict[str, SecretStr], expected_report: dict[str, str]
) -> None:
    client = await open_client_with(**setting_overrides)

    response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == expected_report


async def test_health_marks_a_store_slower_than_the_deadline_down(
    api: FastAPI, client: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def ping_that_never_answers() -> bool:
        await anyio.sleep(10)
        return True

    monkeypatch.setattr(health_router, "STORE_CHECK_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(api.state.valkey_client, "ping", ping_that_never_answers)

    response = await client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "postgres": "ok", "valkey": "down"}
