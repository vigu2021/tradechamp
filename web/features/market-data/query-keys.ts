import type { CandlesRequest } from "@/features/market-data/api";

export const marketDataKeys = {
  instruments: ["market-data", "instruments"] as const,
  watchlist: ["market-data", "watchlist"] as const,
  availablePairs: ["market-data", "available-pairs"] as const,
  /** An unfinished block ends at the newest saved minute, so its `until` changes when more of it is saved. */
  candles: (request: CandlesRequest) =>
    ["market-data", "candles", request] as const,
};
