import type { Instrument } from "@/features/market-data/types";
import type { Market } from "@/lib/api/generated";

export const MARKET_NAMES: Record<Market, string> = {
  spot: "Spot",
  perp: "Futures",
};

/** "BTC/USDT" */
export function formatTradingPair({
  baseAsset,
  quoteAsset,
}: Instrument): string {
  return `${baseAsset}/${quoteAsset}`;
}

/** "BTC/USDT Futures" */
export function formatTradingPairAndMarket(instrument: Instrument): string {
  return `${formatTradingPair(instrument)} ${MARKET_NAMES[instrument.market]}`;
}
