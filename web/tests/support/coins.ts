import type { Instrument } from "@/features/chart/types";

export function instrument(changes: Partial<Instrument> = {}): Instrument {
  return {
    id: 1,
    isTrading: true,
    symbol: "BTCUSDT",
    baseAsset: "BTC",
    quoteAsset: "USDT",
    market: "perp",
    history: {
      oldestOpenTime: Date.parse("2022-01-01T00:00Z"),
      newestOpenTime: Date.parse("2026-12-28T06:17Z"),
    },
    lastPrice: "48345.26",
    price24hAgo: "50000",
    ...changes,
  };
}
