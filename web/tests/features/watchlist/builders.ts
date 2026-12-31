import type { WatchedInstrument } from "@/features/watchlist/types";
import { instrument } from "@/tests/support/coins";

export function watchedInstrument(
  changes: Partial<WatchedInstrument> = {},
): WatchedInstrument {
  const { id, symbol, baseAsset, quoteAsset, market, history } = instrument();
  return {
    id,
    symbol,
    baseAsset,
    quoteAsset,
    market,
    history,
    isReady: true,
    isTrading: true,
    status: "up_to_date",
    loadedPercent: 99,
    ...changes,
  };
}
