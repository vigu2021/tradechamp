"""Ask Binance for its symbols, its time and 1-minute candles, within its limits.

Its answers are described in `answers.py` next to it. No other file knows how Binance works.
"""

import math
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from typing import Final

import httpx2
import structlog
from anyio import Lock, current_time, sleep
from pydantic import BaseModel, ValidationError

from app.candles.types import MINUTE_LENGTH, MinuteCandle
from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.instruments.binance.answers import CandlePage, CandleRow, Clock, Refusal, SymbolList
from app.instruments.errors import InstrumentError
from app.instruments.models import Market
from app.instruments.types import LiveMinute, TradingPair

BASE_URLS: Final[dict[Market, str]] = {Market.PERP: "https://fapi.binance.com/fapi/v1"}
MAX_CANDLES_PER_PAGE: Final = 1000
# Binance still changed candles up to 5.8 seconds after they ended.
SETTLING_TIME: Final = timedelta(seconds=60)

# That uses half of the limit.
SECONDS_BETWEEN_REQUESTS: Final[dict[Market, float]] = {Market.PERP: 0.25}
REQUEST_TIMEOUT_SECONDS: Final = 10

SLOW_DOWN_STATUSES: Final = frozenset({429, 418})
MAX_SLOW_DOWN_WAIT_SECONDS: Final = 120
# For an answer that doesn't say how long. Binance counts requests per minute.
DEFAULT_SLOW_DOWN_WAIT_SECONDS: Final = 60

TRADING_STATUS: Final = "TRADING"
# Left out: dated futures, which end on a fixed day, and a perpetual being delisted.
PERPETUAL_CONTRACT_TYPES: Final = frozenset({"PERPETUAL", "TRADIFI_PERPETUAL"})

log = structlog.get_logger()

type BinanceClients = Mapping[Market, BinanceClient]


def create_binance_clients(http_client: httpx2.AsyncClient) -> BinanceClients:
    """One for every market."""
    return {market: BinanceClient(http_client, market) for market in Market}


class BinanceClient:
    """Asks about one market, since each has a request limit of its own. It spaces out its requests, so everything in a
    process that calls the same market should share one.

    Every method raises `AppError(InstrumentError.EXCHANGE_UNAVAILABLE)` if Binance gives no usable answer, without trying
    again: the caller knows better when to. Candles come oldest first, at most `MAX_CANDLES_PER_PAGE` at once.
    """

    def __init__(self, http_client: httpx2.AsyncClient, market: Market) -> None:
        self._http_client = http_client
        self._market = market
        self._next_request_time = 0.0
        self._turn_lock = Lock()

    async def fetch_trading_pairs(self) -> list[TradingPair]:
        """Every perpetual that is trading now."""
        response = await self._get("exchangeInfo", {})
        symbol_list = _read_answer(response, SymbolList)

        return [
            TradingPair(
                symbol=listed_symbol.symbol, base_asset=listed_symbol.base_asset, quote_asset=listed_symbol.quote_asset, market=self._market
            )
            for listed_symbol in symbol_list.symbols
            if listed_symbol.status == TRADING_STATUS and listed_symbol.contract_type in PERPETUAL_CONTRACT_TYPES
        ]

    async def fetch_last_finished_open_time(self) -> UtcDateTime:
        """When the newest candle opened that is finished, by Binance's clock, and won't change any more.

        At 14:21:35 that is 14:19: the candle of 14:20 ended only 35 seconds ago.
        """
        # The list of symbols has a time too, but on futures that one can be hours old.
        response = await self._get("time", {})
        clock = _read_answer(response, Clock)

        newest_possible_open_time = from_milliseconds(clock.server_time_milliseconds) - SETTLING_TIME - MINUTE_LENGTH
        return newest_possible_open_time.replace(second=0, microsecond=0)

    async def fetch_candles(self, symbol: str, *, start: UtcDateTime, end: UtcDateTime) -> list[MinuteCandle]:
        """The first candles that open from `start` up to and including `end`, which can't be before `start`."""
        query = {
            "symbol": symbol,
            "interval": "1m",
            "limit": MAX_CANDLES_PER_PAGE,
            "startTime": _to_milliseconds(start),
            "endTime": _to_milliseconds(end),
        }
        response = await self._get("klines", query)
        candle_page = _read_answer(response, CandlePage)
        candles = [_to_minute_candle(row) for row in candle_page.root]

        # One saved with a later time would hide every minute before it from the next load.
        if any(not start <= candle.open_time <= end for candle in candles):
            log.error("binance_candles_out_of_range", symbol=symbol, start=start.isoformat(), end=end.isoformat())
            raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE)

        return candles

    async def fetch_recent_minutes(self, symbol: str, count: int) -> list[LiveMinute]:
        """The newest minutes, the unfinished one included. A new coin can have fewer."""
        response = await self._get("klines", {"symbol": symbol, "interval": "1m", "limit": count})
        candle_page = _read_answer(response, CandlePage)
        return [_to_live_minute(row) for row in candle_page.root]

    async def _get(self, endpoint: str, query: Mapping[str, str | int]) -> httpx2.Response:
        """Returns any answer except one that tells us to slow down, so it can be a refusal."""
        await self._wait_for_turn()

        try:
            response = await self._http_client.get(f"{BASE_URLS[self._market]}/{endpoint}", params=query, timeout=REQUEST_TIMEOUT_SECONDS)
        except (httpx2.TransportError, httpx2.DecodingError) as error:
            log.warning("binance_connection_failed", market=self._market, exception_type=type(error).__name__)
            raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE) from error

        if response.status_code in SLOW_DOWN_STATUSES:
            wait_seconds = requested_wait_seconds(response.headers.get("Retry-After"))
            log.warning("binance_slow_down", market=self._market, http_status=response.status_code, wait_seconds=wait_seconds)
            self._pause_requests(wait_seconds)
            raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE, retry_after_seconds=wait_seconds)

        return response

    async def _wait_for_turn(self) -> None:
        """Raises `AppError(InstrumentError.EXCHANGE_UNAVAILABLE)`, with the time left, if Binance's pause is too long to wait."""
        # Only the wait takes turns, not the request, or one slow answer would hold up everyone.
        async with self._turn_lock:
            # An earlier request can be told to slow down during this wait, so look again after it.
            while (wait_seconds := self._next_request_time - current_time()) > 0:
                if wait_seconds > MAX_SLOW_DOWN_WAIT_SECONDS:
                    log.error("binance_pause_too_long", market=self._market, wait_seconds=math.ceil(wait_seconds))
                    raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE, retry_after_seconds=math.ceil(wait_seconds))
                await sleep(wait_seconds)

            self._pause_requests(SECONDS_BETWEEN_REQUESTS[self._market])

    def _pause_requests(self, wait_seconds: float) -> None:
        """Never shortens a longer pause, such as when Binance says to wait 0 seconds."""
        self._next_request_time = max(self._next_request_time, current_time() + wait_seconds)


def requested_wait_seconds(retry_after: str | None) -> int:
    """From the `Retry-After` header of an answer that tells us to slow down."""
    return int(retry_after) if retry_after is not None and retry_after.isdecimal() else DEFAULT_SLOW_DOWN_WAIT_SECONDS


def from_milliseconds(milliseconds: int) -> UtcDateTime:
    return UNIX_EPOCH + timedelta(milliseconds=milliseconds)


def _read_answer[Answer: BaseModel](response: httpx2.Response, answer_model: type[Answer]) -> Answer:
    """Raises `AppError(InstrumentError.EXCHANGE_UNAVAILABLE)` for a refusal, or an answer in another format."""
    if not response.is_success:
        log.error("binance_request_refused", http_status=response.status_code, binance_code=_refusal_code(response))
        raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE)

    try:
        return answer_model.model_validate_json(response.content)
    except ValidationError as error:
        log.exception("binance_answer_unreadable")
        raise AppError(InstrumentError.EXCHANGE_UNAVAILABLE) from error


def _refusal_code(response: httpx2.Response) -> int | None:
    """Binance's own error code. None if a server in front of Binance refused."""
    try:
        return Refusal.model_validate_json(response.content).code
    except ValidationError:
        return None


def _to_minute_candle(row: CandleRow) -> MinuteCandle:
    return MinuteCandle(
        open_time=from_milliseconds(row.open_time_milliseconds),
        open=Decimal(row.open),
        high=Decimal(row.high),
        low=Decimal(row.low),
        close=Decimal(row.close),
        volume=Decimal(row.volume),
    )


def _to_live_minute(row: CandleRow) -> LiveMinute:
    return LiveMinute(
        open_time=from_milliseconds(row.open_time_milliseconds),
        open=Decimal(row.open),
        high=Decimal(row.high),
        low=Decimal(row.low),
        close=Decimal(row.close),
        volume=Decimal(row.volume),
        trade_count=row.trade_count,
    )


def _to_milliseconds(moment: UtcDateTime) -> int:
    return (moment - UNIX_EPOCH) // timedelta(milliseconds=1)
