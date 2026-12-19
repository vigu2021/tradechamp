import httpx2
import pytest
from pydantic import SecretStr

from tests.helpers import UNREACHABLE_DATABASE_URL, UNREACHABLE_VALKEY_URL, OpenClient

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
