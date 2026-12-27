"""A stand-in for Binance: it serves real answers recorded on 2026-12-27, and picks candles the way Binance does."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Final

import httpx2
from anyio.lowlevel import checkpoint

from app.core.time import UNIX_EPOCH, UtcDateTime

RECORDED_ANSWERS: Final = Path(__file__).parent / "recorded_binance_answers"
SYMBOL_LIST_FILES: Final = {"api.binance.com": "spot_symbols.json", "fapi.binance.com": "futures_symbols.json"}
UNKNOWN_SYMBOL_REFUSAL: Final = {"code": -1121, "msg": "Invalid symbol."}
START_AFTER_END_REFUSAL: Final = {"code": -1023, "msg": "Start time is greater than end time."}
MAX_REQUESTS_IN_A_TEST: Final = 200

type CandleRow = list[int | str]


@dataclass
class FakeBinance:
    """`now` is Binance's clock: a candle that opens later isn't there yet."""

    rows: list[CandleRow]
    now: UtcDateTime
    requests: list[httpx2.Request] = field(default_factory=list)
    # Given instead of the normal answers, in order, until none is left.
    failures: list[httpx2.Response | httpx2.RequestError] = field(default_factory=list)
    before_answering: Callable[[httpx2.Request], None] | None = None

    def open_http_client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self._answer))

    def candle_requests(self) -> list[httpx2.Request]:
        return [request for request in self.requests if request.url.path.endswith("/klines")]

    async def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        assert len(self.requests) < MAX_REQUESTS_IN_A_TEST, "the load never ends"
        if self.before_answering is not None:
            self.before_answering(request)
        # Lets other callers go on while this one waits for its answer, as a real request does.
        await checkpoint()

        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, httpx2.RequestError):
                raise failure
            return failure

        endpoint = request.url.path.rsplit("/", maxsplit=1)[-1]
        answers = {"time": self._answer_time, "exchangeInfo": _answer_symbol_list, "klines": self._answer_candles}
        return answers[endpoint](request)

    def _answer_time(self, _request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"serverTime": milliseconds(self.now)})

    def _answer_candles(self, request: httpx2.Request) -> httpx2.Response:
        query = request.url.params
        assert query["interval"] == "1m"
        limit = int(query["limit"])
        start, end = int(query["startTime"]), int(query["endTime"])
        # Spot sends an empty page instead.
        if start > end and request.url.host == "fapi.binance.com":
            return httpx2.Response(400, json=START_AFTER_END_REFUSAL)

        matching_rows = [row for row in self.rows if start <= int(row[0]) <= min(end, milliseconds(self.now))]
        return httpx2.Response(200, json=matching_rows[:limit])


def recorded_rows(file_name: str) -> list[CandleRow]:
    return json.loads((RECORDED_ANSWERS / file_name).read_text())


def milliseconds(moment: UtcDateTime) -> int:
    return (moment - UNIX_EPOCH) // timedelta(milliseconds=1)


def _answer_symbol_list(request: httpx2.Request) -> httpx2.Response:
    """Spot answers for the symbol asked about, or refuses. Futures always sends its whole list."""
    symbol_list = json.loads((RECORDED_ANSWERS / SYMBOL_LIST_FILES[request.url.host]).read_text())
    if request.url.host == "fapi.binance.com":
        return httpx2.Response(200, json=symbol_list)

    symbols = [listed for listed in symbol_list["symbols"] if listed["symbol"] == request.url.params["symbol"]]
    if not symbols:
        return httpx2.Response(400, json=UNKNOWN_SYMBOL_REFUSAL)
    return httpx2.Response(200, json={**symbol_list, "symbols": symbols})
