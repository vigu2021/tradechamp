import type { WatchStatus } from "@/lib/api/generated";
import type { History, TradingPair } from "@/lib/coins";

/** A coin on the watchlist. Only a ready one has a chart. */
export type WatchedInstrument = TradingPair & {
  id: number;
  isReady: boolean;
  /** What the worker last saw at Binance, whatever the status says. */
  isTrading: boolean;
  history: History | null;
  status: WatchStatus;
  loadedPercent: number;
};
