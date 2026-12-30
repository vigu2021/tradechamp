import type { Instrument } from "@/features/market-data/types";
import type { Market } from "@/lib/api/generated";

export const MARKET_NAMES: Record<Market, string> = {
  spot: "Spot",
  perp: "Futures",
};

const QUOTE_ASSET = "USDT";

/** "BTCUSDT" becomes "BTC/USDT". Any other symbol stays as Binance writes it. */
export function formatTradingPair(symbol: string): string {
  return symbol.endsWith(QUOTE_ASSET) && symbol !== QUOTE_ASSET
    ? `${symbol.slice(0, -QUOTE_ASSET.length)}/${QUOTE_ASSET}`
    : symbol;
}

/** "BTC/USDT Futures" */
export function formatTradingPairAndMarket({
  symbol,
  market,
}: Instrument): string {
  return `${formatTradingPair(symbol)} ${MARKET_NAMES[market]}`;
}
