"""`GET /health`: whether the API can reach Postgres and Valkey."""

from collections.abc import Awaitable
from http import HTTPStatus
from typing import Literal

import anyio
import structlog
from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import DatabaseEngine
from app.core.errors.handlers import STORES_BY_OUTAGE_EXCEPTION
from app.core.valkey import ValkeyClient

STORE_CHECK_TIMEOUT_SECONDS = 1
STORE_DOWN_EXCEPTIONS = (*STORES_BY_OUTAGE_EXCEPTION, TimeoutError)

log = structlog.get_logger()
router = APIRouter()

type StoreStatus = Literal["ok", "down"]


class HealthReport(BaseModel):
    status: Literal["ok", "degraded"]
    postgres: StoreStatus
    valkey: StoreStatus


@router.get("/health")
async def health(response: Response, database_engine: DatabaseEngine, valkey_client: ValkeyClient) -> HealthReport:
    """Check Postgres and Valkey, each for at most 1 s. Answers 503 when either is down."""
    postgres = await _check_store("postgres", _select_one(database_engine))
    valkey = await _check_store("valkey", valkey_client.ping())
    if "down" in (postgres, valkey):
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
        return HealthReport(status="degraded", postgres=postgres, valkey=valkey)
    return HealthReport(status="ok", postgres=postgres, valkey=valkey)


async def _check_store(store: str, store_check: Awaitable[object]) -> StoreStatus:
    """Down if the store can't be reached or takes over 1 s; only the exception type is logged."""
    try:
        with anyio.fail_after(STORE_CHECK_TIMEOUT_SECONDS):
            await store_check
    except STORE_DOWN_EXCEPTIONS as exception:
        log.warning("health_check_failed", store=store, exception_type=type(exception).__name__)
        return "down"
    return "ok"


async def _select_one(database_engine: AsyncEngine) -> None:
    async with database_engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
