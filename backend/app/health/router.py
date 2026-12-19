"""`GET /health`: whether the API can reach Postgres and Valkey."""

import asyncio
from http import HTTPStatus
from typing import Final, Literal

import anyio
import structlog
from fastapi import APIRouter, Response
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import DatabaseEngine
from app.core.errors.handlers import STORES_BY_OUTAGE_EXCEPTION
from app.core.valkey import ValkeyClient

STORE_CHECK_TIMEOUT_SECONDS: Final = 1
STORE_DOWN_EXCEPTIONS: Final = (*STORES_BY_OUTAGE_EXCEPTION, TimeoutError)

log = structlog.get_logger()
router = APIRouter()

type StoreStatus = Literal["ok", "down"]


class HealthReport(BaseModel):
    status: Literal["ok", "degraded"]
    postgres: StoreStatus
    valkey: StoreStatus


@router.get("/health")
async def health(response: Response, database_engine: DatabaseEngine, valkey_client: ValkeyClient) -> HealthReport:
    """Check Postgres and Valkey at the same time, each for at most 1 s. Answers 503 when either is down."""
    postgres, valkey = await asyncio.gather(_check_postgres(database_engine), _check_valkey(valkey_client))
    if "down" in (postgres, valkey):
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
        return HealthReport(status="degraded", postgres=postgres, valkey=valkey)
    return HealthReport(status="ok", postgres=postgres, valkey=valkey)


async def _check_postgres(database_engine: AsyncEngine) -> StoreStatus:
    """Down if `SELECT 1` fails or takes over 1 s; only the exception type is logged."""
    try:
        with anyio.fail_after(STORE_CHECK_TIMEOUT_SECONDS):
            async with database_engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
    except STORE_DOWN_EXCEPTIONS as exception:
        log.warning("health_check_failed", store="postgres", exception_type=type(exception).__name__)
        return "down"
    return "ok"


async def _check_valkey(valkey_client: Redis) -> StoreStatus:
    """Down if `PING` fails or takes over 1 s; only the exception type is logged."""
    try:
        with anyio.fail_after(STORE_CHECK_TIMEOUT_SECONDS):
            await valkey_client.ping()
    except STORE_DOWN_EXCEPTIONS as exception:
        log.warning("health_check_failed", store="valkey", exception_type=type(exception).__name__)
        return "down"
    return "ok"
