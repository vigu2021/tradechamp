"""What routes get from the web request: an instrument's ID, and the way to ask Binance."""

from collections.abc import AsyncIterator
from typing import Annotated, Final

import httpx2
from fastapi import Depends, Path

from app.instruments.binance.client import BinanceClients, create_binance_clients

LARGEST_POSTGRES_BIGINT: Final = 2**63 - 1

InstrumentId = Annotated[int, Path(ge=1, le=LARGEST_POSTGRES_BIGINT)]


async def get_binance_clients() -> AsyncIterator[BinanceClients]:
    """For this request only: an admin asks Binance a few times a day, too rarely to share its request spacing."""
    async with httpx2.AsyncClient() as http_client:
        yield create_binance_clients(http_client)


BinanceClientsForRequest = Annotated[BinanceClients, Depends(get_binance_clients)]
