import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  addToWatchlist,
  listAvailablePairs,
  listWatchlist,
  removeFromWatchlist,
} from "@/features/market-data/api";
import type { TradingPair } from "@/features/market-data/types";
import type {
  TradingPairResponse,
  WatchedInstrumentResponse,
} from "@/lib/api/generated";

const PAIR: TradingPair = {
  symbol: "SOLUSDT",
  baseAsset: "SOL",
  quoteAsset: "USDT",
  market: "perp",
};
const PAIR_RESPONSE: TradingPairResponse = {
  symbol: "SOLUSDT",
  base_asset: "SOL",
  quote_asset: "USDT",
  market: "perp",
};
const { signal } = new AbortController();

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

it("listWatchlist reads each coin", async () => {
  const response: WatchedInstrumentResponse = {
    ...PAIR_RESPONSE,
    id: 7,
    is_ready: false,
    is_trading: true,
    oldest_open_time: "2026-12-01T00:00:00Z",
    newest_open_time: "2026-12-01T00:01:00Z",
    status: "loading",
    loaded_percent: 40,
  };
  fetchMock.mockResolvedValue(Response.json([response]));

  await expect(listWatchlist(signal)).resolves.toEqual([
    {
      ...PAIR,
      id: 7,
      isReady: false,
      isTrading: true,
      history: {
        oldestOpenTime: Date.parse("2026-12-01T00:00Z"),
        newestOpenTime: Date.parse("2026-12-01T00:01Z"),
      },
      status: "loading",
      loadedPercent: 40,
    },
  ]);
  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/market-data/watchlist");
});

it("listAvailablePairs reads each pair", async () => {
  fetchMock.mockResolvedValue(Response.json([PAIR_RESPONSE]));

  await expect(listAvailablePairs(signal)).resolves.toEqual([PAIR]);
  expect(fetchMock.mock.calls[0]?.[0]).toBe(
    "/api/market-data/watchlist/available",
  );
});

it("addToWatchlist posts the symbol and the market", async () => {
  fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

  await addToWatchlist(PAIR);

  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
    "/api/market-data/watchlist",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ symbol: "SOLUSDT", market: "perp" }),
    }),
  );
});

it("removeFromWatchlist deletes that coin", async () => {
  fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

  await removeFromWatchlist(7);

  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
    "/api/market-data/watchlist/7",
    expect.objectContaining({ method: "DELETE" }),
  );
});
