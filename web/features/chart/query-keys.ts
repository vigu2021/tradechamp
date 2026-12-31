import type { CandlesRequest } from "@/features/chart/api";

export const chartKeys = {
  /** An unfinished block ends at the newest saved minute, so its `until` changes when more of it is saved. */
  candles: (request: CandlesRequest) => ["chart", "candles", request] as const,
};
