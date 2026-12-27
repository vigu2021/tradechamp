"""Ask Binance for its symbols, its time and 1-minute candles. The only file that knows Binance's addresses, format and limits."""

from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from math import ceil
from typing import Annotated, Final, NamedTuple

import httpx2
import structlog
from anyio import Lock, current_time, sleep
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.core.errors.codes import AppError
from app.core.time import UNIX_EPOCH, UtcDateTime
from app.market_data.errors import MarketDataError, SymbolNotTradingError
from app.market_data.models import Market
from app.market_data.schemas import MINUTE_LENGTH, MinuteCandle

BASE_URLS: Final[dict[Market, str]] = {Market.SPOT: "https://api.binance.com/api/v3", Market.PERP: "https://fapi.binance.com/fapi/v1"}
MAX_CANDLES_PER_PAGE: Final = 1000
# Binance still changed candles up to 3.5 seconds after they ended.
SETTLING_TIME: Final = timedelta(seconds=60)

# 4 requests a second use half of the futures limit, which leaves room for the live worker.
SECONDS_BETWEEN_REQUESTS: Final = 0.25
REQUEST_TIMEOUT_SECONDS: Final = 10
RETRY_WAITS_SECONDS: Final = (1, 2, 4, 8, 16)

SLOW_DOWN_STATUSES: Final = frozenset({429, 418})
MAX_SLOW_DOWN_WAIT_SECONDS: Final = 120
# For an answer that doesn't say how long. Binance counts requests per minute.
DEFAULT_SLOW_DOWN_WAIT_SECONDS: Final = 60

TRADING_STATUS: Final = "TRADING"
# Any other type is refused as unknown: dated futures, which end on a fixed day, and a perpetual being delisted.
PERPETUAL_CONTRACT_TYPES: Final = frozenset({"PERPETUAL", "TRADIFI_PERPETUAL"})
# "Invalid symbol", "illegal characters" (as in BTC/USDT) and "empty".
UNKNOWN_SYMBOL_CODES: Final = frozenset({-1121, -1100, -1105})

log = structlog.get_logger()

# Binance sends prices as text. A number would already have lost decimals, so it is refused.
# A negative one passes, so that Postgres refuses it and names the candle.
type DecimalText = Annotated[str, Field(pattern=r"^-?\d+(\.\d+)?$")]


class BinanceClient:
    """Spaces out its requests, so everything in a process that calls Binance should share one.

    Every method takes a normalized symbol, and raises `AppError(MarketDataError.EXCHANGE_UNAVAILABLE)` if Binance gives
    no usable answer. Candles come oldest first, at most `MAX_CANDLES_PER_PAGE` at once.
    """

    def __init__(self, http_client: httpx2.AsyncClient) -> None:
        self._http_client = http_client
        self._next_request_time = 0.0
        self._request_lock = Lock()

    async def check_symbol_is_trading(self, symbol: str, market: Market) -> None:
        """Raises `AppError(MarketDataError.SYMBOL_NOT_FOUND)` for an unknown symbol or a dated future, and
        `SymbolNotTradingError` for a symbol Binance has stopped or not started yet."""
        # Spot answers for one symbol only. Futures ignores the filter and always sends its whole list.
        response = await self._get(f"{BASE_URLS[market]}/exchangeInfo", {"symbol": symbol})
        if _refusal_code(response) in UNKNOWN_SYMBOL_CODES:
            raise AppError(MarketDataError.SYMBOL_NOT_FOUND)

        symbol_list = _read_answer(response, _symbol_list_format)
        listed_symbol = next((listed for listed in symbol_list.symbols if listed.symbol == symbol), None)
        is_dated_future = market is Market.PERP and listed_symbol and listed_symbol.contract_type not in PERPETUAL_CONTRACT_TYPES
        if listed_symbol is None or is_dated_future:
            raise AppError(MarketDataError.SYMBOL_NOT_FOUND)

        if listed_symbol.status != TRADING_STATUS:
            raise SymbolNotTradingError(symbol, listed_symbol.status)

    async def fetch_newest_finished_candles(self, symbol: str, market: Market) -> list[MinuteCandle]:
        return await self._fetch_finished_candles(symbol, market)

    async def fetch_finished_candles_from(self, symbol: str, market: Market, start: UtcDateTime) -> list[MinuteCandle]:
        """The first finished candles that open at `start` or later. Empty if there are none yet."""
        return await self._fetch_finished_candles(symbol, market, startTime=_to_milliseconds(start))

    async def fetch_candles_before(self, symbol: str, market: Market, end: UtcDateTime) -> list[MinuteCandle]:
        """The last candles that open before `end`, which must be a finished minute. Empty if the coin is newer."""
        # Binance includes the candle that opens at `endTime`.
        return await self._fetch_candles(symbol, market, endTime=_to_milliseconds(end - MINUTE_LENGTH))

    async def _fetch_finished_candles(self, symbol: str, market: Market, **time_limit: int) -> list[MinuteCandle]:
        # Asked before the candles: asked after, a minute could end in between and look finished while half built.
        binance_time = await self._fetch_binance_time(market)
        candles = await self._fetch_candles(symbol, market, **time_limit)

        return [candle for candle in candles if candle.open_time + MINUTE_LENGTH + SETTLING_TIME <= binance_time]

    async def _fetch_binance_time(self, market: Market) -> UtcDateTime:
        response = await self._get(f"{BASE_URLS[market]}/time", {})
        clock = _read_answer(response, _clock_format)

        return _from_milliseconds(clock.server_time_milliseconds)

    async def _fetch_candles(self, symbol: str, market: Market, **time_limit: int) -> list[MinuteCandle]:
        query = {"symbol": symbol, "interval": "1m", "limit": MAX_CANDLES_PER_PAGE, **time_limit}
        response = await self._get(f"{BASE_URLS[market]}/klines", query)
        rows = _read_answer(response, _candle_rows_format)

        return [_to_minute_candle(row) for row in rows]

    async def _get(self, url: str, query: Mapping[str, str | int]) -> httpx2.Response:
        """Returns the first answer that trying again wouldn't change, which can be a refusal."""
        # One request and its retries at a time, so nobody asks while another caller was told to slow down.
        async with self._request_lock:
            remaining_waits = iter(RETRY_WAITS_SECONDS)

            while True:
                response = await self._get_unless_connection_fails(url, query)
                if response is not None and not _is_temporary_failure(response):
                    return response

                requested_wait_seconds = None if response is None else _requested_wait_seconds(response)
                if requested_wait_seconds is not None:
                    self._pause_requests(requested_wait_seconds)

                usual_wait_seconds = next(remaining_waits, None)
                if usual_wait_seconds is None:
                    log.error("binance_unavailable", requested_wait_seconds=requested_wait_seconds)
                    raise AppError(MarketDataError.EXCHANGE_UNAVAILABLE, retry_after_seconds=requested_wait_seconds)

                if requested_wait_seconds is None:
                    self._pause_requests(usual_wait_seconds)

    async def _get_unless_connection_fails(self, url: str, query: Mapping[str, str | int]) -> httpx2.Response | None:
        await self._wait_for_turn()

        try:
            response = await self._http_client.get(url, params=query, timeout=REQUEST_TIMEOUT_SECONDS)
        except (httpx2.TransportError, httpx2.DecodingError) as error:
            log.warning("binance_connection_failed", exception_type=type(error).__name__)
            return None

        if _is_temporary_failure(response):
            log.warning("binance_request_failed", http_status=response.status_code, retry_after=response.headers.get("Retry-After"))
        return response

    async def _wait_for_turn(self) -> None:
        """Raises `AppError(MarketDataError.EXCHANGE_UNAVAILABLE)`, with the time left, if Binance's pause is too long to wait."""
        wait_seconds = self._next_request_time - current_time()
        if wait_seconds > MAX_SLOW_DOWN_WAIT_SECONDS:
            log.error("binance_pause_too_long", wait_seconds=ceil(wait_seconds))
            raise AppError(MarketDataError.EXCHANGE_UNAVAILABLE, retry_after_seconds=ceil(wait_seconds))

        if wait_seconds > 0:
            await sleep(wait_seconds)
        self._pause_requests(SECONDS_BETWEEN_REQUESTS)

    def _pause_requests(self, wait_seconds: float) -> None:
        """Never shortens a longer pause, such as when Binance says to wait 0 seconds."""
        self._next_request_time = max(self._next_request_time, current_time() + wait_seconds)


def _is_temporary_failure(response: httpx2.Response) -> bool:
    return response.is_server_error or response.status_code in {*SLOW_DOWN_STATUSES, httpx2.codes.REQUEST_TIMEOUT}


def _requested_wait_seconds(response: httpx2.Response) -> int | None:
    """How long Binance tells us to stay away, or None if it doesn't ask us to slow down."""
    if response.status_code not in SLOW_DOWN_STATUSES:
        return None

    retry_after = response.headers.get("Retry-After", "")
    return int(retry_after) if retry_after.isdecimal() else DEFAULT_SLOW_DOWN_WAIT_SECONDS


def _read_answer[Answer](response: httpx2.Response, answer_format: TypeAdapter[Answer]) -> Answer:
    """Raises `AppError(MarketDataError.EXCHANGE_UNAVAILABLE)` for a refusal, or an answer in another format."""
    if not response.is_success:
        log.error("binance_request_refused", http_status=response.status_code, binance_code=_refusal_code(response))
        raise AppError(MarketDataError.EXCHANGE_UNAVAILABLE)

    try:
        return answer_format.validate_json(response.content)
    except ValidationError as error:
        log.exception("binance_answer_unreadable")
        raise AppError(MarketDataError.EXCHANGE_UNAVAILABLE) from error


def _refusal_code(response: httpx2.Response) -> int | None:
    """Binance's own error code. None for a normal answer, or a refusal from a server in front of Binance."""
    if response.is_success:
        return None

    try:
        return _Refusal.model_validate_json(response.content).code
    except ValidationError:
        return None


def _to_minute_candle(row: _CandleRow) -> MinuteCandle:
    return MinuteCandle(
        open_time=_from_milliseconds(row.open_time_milliseconds),
        open=Decimal(row.open),
        high=Decimal(row.high),
        low=Decimal(row.low),
        close=Decimal(row.close),
        volume=Decimal(row.volume),
    )


def _to_milliseconds(moment: UtcDateTime) -> int:
    return (moment - UNIX_EPOCH) // timedelta(milliseconds=1)


def _from_milliseconds(milliseconds: int) -> UtcDateTime:
    return UNIX_EPOCH + timedelta(milliseconds=milliseconds)


class _Refusal(BaseModel):
    code: int


class _Clock(BaseModel):
    server_time_milliseconds: int = Field(alias="serverTime")


class _ListedSymbol(BaseModel):
    symbol: str
    status: str
    # Only futures have one.
    contract_type: str | None = Field(alias="contractType", default=None)


class _SymbolList(BaseModel):
    symbols: list[_ListedSymbol]


class _CandleRow(NamedTuple):
    """Binance sends each candle as a list, so the order of these fields matters."""

    open_time_milliseconds: int
    open: DecimalText
    high: DecimalText
    low: DecimalText
    close: DecimalText
    volume: DecimalText
    close_time_milliseconds: int
    volume_in_usdt: str
    trade_count: int
    taker_buy_volume: str
    taker_buy_volume_in_usdt: str
    unused: str


_clock_format = TypeAdapter(_Clock)
_symbol_list_format = TypeAdapter(_SymbolList)
_candle_rows_format = TypeAdapter(list[_CandleRow])
