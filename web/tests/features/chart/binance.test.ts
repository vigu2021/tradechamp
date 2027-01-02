import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  listBinanceCandles,
  MAX_BINANCE_CANDLES,
  openCandleStream,
  readStreamMessage,
  TooManyRequestsError,
} from "@/features/chart/binance";
import { FakeBinance } from "@/tests/features/chart/fake-binance";

/** Both recorded from Binance on 2027-01-01, for the same minute. */
const RECORDED_MESSAGE = `{"e":"kline","E":1798743374755,"s":"ETHUSDT","k":{"t":1798743360000, "T":1798743419999, "s":"ETHUSDT", "i":"1m", "f":9342246124, "L":9342247789, "o":"1580.10", "c":"1580.76", "h":"1581.28", "l":"1580.10", "v":"1482.132", "n":1666, "x":false, "q":"2342745.69750", "V":"1203.638", "Q":"1902414.83193", "B":"0"}}`;
const RECORDED_ANSWER = `[[1798743360000,"1580.10","1581.28","1580.10","1580.99","1434.289",1798743419999,"2267111.38459",1515,"1187.318","1876616.82873","0"]]`;

let binance: FakeBinance;

beforeEach(() => {
  binance = new FakeBinance();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the stream", () => {
  it("is asked for one coin and timeframe", () => {
    openCandleStream("BTCUSDT", "4h");

    expect(binance.socket.url).toBe(
      "wss://fstream.binance.com/market/ws/btcusdt@kline_4h",
    );
  });

  it("sends candles", () => {
    expect(readStreamMessage(RECORDED_MESSAGE)).toEqual({
      kind: "candle",
      candle: {
        openTime: 1798743360000,
        open: 1580.1,
        high: 1581.28,
        low: 1580.1,
        close: 1580.76,
        volume: 1482.132,
        exact: {
          open_time: "2026-12-31T18:56:00.000Z",
          open: "1580.1",
          high: "1581.28",
          low: "1580.1",
          close: "1580.76",
          volume: "1482.132",
        },
        tradeCount: 1666,
      },
      sentAt: 1798743374755,
    });
  });

  it.each([
    ["1580.10", "1580.1"],
    ["1580.00", "1580"],
    ["100", "100"],
    ["0.00000380", "0.0000038"],
  ])("writes %s like our API does, as %s", (binanceText, text) => {
    const message = readStreamMessage(
      RECORDED_MESSAGE.replace("1580.76", binanceText),
    );

    expect(message).toMatchObject({ candle: { exact: { close: text } } });
  });

  it("answers heartbeats", () => {
    const answer = '{"result":["btcusdt@kline_1m"],"id":3}';

    expect(readStreamMessage(answer)).toEqual({
      kind: "heartbeat answer",
      id: 3,
    });
  });

  it.each([
    ["not JSON", "hello"],
    ["another message", '{"error":{"code":2,"msg":"Invalid request"}}'],
    ["a price that isn't one", RECORDED_MESSAGE.replace('"1580.76"', '"NaN"')],
  ])("is refused when it sends %s", (_what, text) => {
    expect(() => readStreamMessage(text)).toThrow();
  });
});

describe("the request for candles", () => {
  it("reads every candle from the start", async () => {
    binance.answerCandles = async () => new Response(RECORDED_ANSWER);

    await expect(list()).resolves.toMatchObject([
      {
        openTime: 1798743360000,
        exact: { open: "1580.1", high: "1581.28", low: "1580.1" },
        close: 1580.99,
        volume: 1434.289,
        tradeCount: 1515,
      },
    ]);

    const [request] = binance.requests;
    expect(request?.url.origin).toBe("https://fapi.binance.com");
    expect(Object.fromEntries(request?.url.searchParams ?? [])).toEqual({
      symbol: "BTCUSDT",
      interval: "1h",
      startTime: String(Date.parse("2027-01-01T03:00Z")),
      limit: String(MAX_BINANCE_CANDLES),
    });
  });

  it.each([
    418, 429,
  ])("says when Binance answers %d to slow down", async (status) => {
    binance.answerCandles = async () => new Response("", { status });

    await expect(list()).rejects.toThrow(TooManyRequestsError);
  });

  it("fails for any other error, whatever comes with it", async () => {
    binance.answerCandles = async () =>
      new Response(RECORDED_ANSWER, { status: 500 });

    await expect(list()).rejects.not.toThrow(TooManyRequestsError);
  });
});

function list() {
  const start = Date.parse("2027-01-01T03:00Z");
  return listBinanceCandles(
    { symbol: "BTCUSDT", timeframe: "1h", start },
    new AbortController().signal,
  );
}
