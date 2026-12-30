import type { TradingPair } from "@/features/market-data/types";
import type { Market } from "@/lib/api/generated";

export const MARKET_NAMES: Record<Market, string> = {
  spot: "Spot",
  perp: "Futures",
};

/** "BTC/USDT" */
export function formatTradingPair({
  baseAsset,
  quoteAsset,
}: TradingPair): string {
  return `${baseAsset}/${quoteAsset}`;
}

/** "BTC/USDT Futures" */
export function formatTradingPairAndMarket(pair: TradingPair): string {
  return `${formatTradingPair(pair)} ${MARKET_NAMES[pair.market]}`;
}

/** "btc" and "btc/usdt" both find BTCUSDT. */
export function matchesSearch(symbol: string, search: string): boolean {
  return searchPosition(symbol, search) >= 0;
}

/** Where in the symbol the search was found, counted from 0, or -1 if it wasn't. */
export function searchPosition(symbol: string, search: string): number {
  return symbol.indexOf(search.replaceAll(/[\s/]/g, "").toUpperCase());
}
