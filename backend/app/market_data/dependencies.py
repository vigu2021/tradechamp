"""What routes get from the web request to ask Binance."""

from collections.abc import AsyncIterator
from typing import Annotated

import httpx2
from fastapi import Depends

from app.market_data.binance.client import BinanceClients, create_binance_clients


async def get_binance_clients() -> AsyncIterator[BinanceClients]:
    """For this request only: an admin asks Binance a few times a day, too rarely to share its request spacing."""
    async with httpx2.AsyncClient() as http_client:
        yield create_binance_clients(http_client)


BinanceClientsForRequest = Annotated[BinanceClients, Depends(get_binance_clients)]
