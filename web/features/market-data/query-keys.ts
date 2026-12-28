import type { CandlesRequest } from "@/features/market-data/api";

export const marketDataKeys = {
  instruments: ["market-data", "instruments"] as const,
  /** `version` is what makes an unfinished block a new one when more of it is saved. */
  candles: (request: CandlesRequest, version: "finished" | number) =>
    ["market-data", "candles", request, version] as const,
};
