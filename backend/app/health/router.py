"""`GET /health`: whether the API can reach Postgres and Valkey."""

import asyncio
from http import HTTPStatus
from typing import Final, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.core.db import DatabaseEngine, postgres_is_reachable
from app.core.valkey import ValkeyClient, valkey_is_reachable

STORE_CHECK_TIMEOUT_SECONDS: Final = 1

router = APIRouter(tags=["health"])

type StoreStatus = Literal["ok", "down"]


class HealthReport(BaseModel):
    status: Literal["ok", "degraded"]
    postgres: StoreStatus
    valkey: StoreStatus


@router.get("/health", responses={503: {"model": HealthReport, "description": "Postgres or Valkey is down: `status` is `degraded`."}})
async def health(response: Response, database_engine: DatabaseEngine, valkey_client: ValkeyClient) -> HealthReport:
    """Check Postgres and Valkey at the same time, each for at most 1 s. Answers 503 when either is down."""
    postgres_reachable, valkey_reachable = await asyncio.gather(
        postgres_is_reachable(database_engine, timeout_seconds=STORE_CHECK_TIMEOUT_SECONDS),
        valkey_is_reachable(valkey_client, timeout_seconds=STORE_CHECK_TIMEOUT_SECONDS),
    )
    postgres, valkey = _store_status(postgres_reachable), _store_status(valkey_reachable)
    if "down" in (postgres, valkey):
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
        return HealthReport(status="degraded", postgres=postgres, valkey=valkey)
    return HealthReport(status="ok", postgres=postgres, valkey=valkey)


def _store_status(reachable: bool) -> StoreStatus:
    return "ok" if reachable else "down"
