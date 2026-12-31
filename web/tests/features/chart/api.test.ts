import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { listCandles, listInstruments } from "@/features/chart/api";
import type { CandleResponse, InstrumentResponse } from "@/lib/api/generated";

const { signal } = new AbortController();

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

it("listInstruments reads each coin", async () => {
  const response: InstrumentResponse = {
    id: 7,
    symbol: "SOLUSDT",
    base_asset: "SOL",
    quote_asset: "USDT",
    market: "perp",
    is_trading: false,
    oldest_open_time: "2026-12-01T00:00:00Z",
    newest_open_time: "2026-12-01T00:01:00Z",
    last_price: "101.5",
    price_24h_ago: null,
  };
  fetchMock.mockResolvedValue(Response.json([response]));

  await expect(listInstruments(signal)).resolves.toEqual([
    {
      id: 7,
      isTrading: false,
      symbol: "SOLUSDT",
      baseAsset: "SOL",
      quoteAsset: "USDT",
      market: "perp",
      history: {
        oldestOpenTime: Date.parse("2026-12-01T00:00Z"),
        newestOpenTime: Date.parse("2026-12-01T00:01Z"),
      },
      lastPrice: "101.5",
      price24hAgo: null,
    },
  ]);
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/chart/instruments");
});

it("listCandles asks for one coin's candles", async () => {
  const response: CandleResponse = {
    open_time: "2026-12-01T00:00:00Z",
    open: "100",
    high: "102",
    low: "99.5",
    close: "101.5",
    volume: "3",
  };
  fetchMock.mockResolvedValue(Response.json([response]));
  const until = Date.parse("2026-12-01T00:01Z");

  const candles = await listCandles(
    { instrumentId: 7, timeframe: "1m", until, count: 1000 },
    signal,
  );

  expect(candles).toEqual([
    {
      openTime: Date.parse("2026-12-01T00:00Z"),
      open: 100,
      high: 102,
      low: 99.5,
      close: 101.5,
      volume: 3,
      exact: response,
    },
  ]);
  expect(fetchMock.mock.calls[0]?.[0]).toBe(
    "/api/chart/instruments/7/candles?timeframe=1m&until=2026-12-01T00%3A01%3A00.000Z&count=1000",
  );
});
