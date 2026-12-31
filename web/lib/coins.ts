/** What the chart and the watchlist share about a coin. */
import type {
  InstrumentResponse,
  Market,
  TradingPairResponse,
} from "@/lib/api/generated";

/** The chart's list of coins. The watchlist forgets it when the coins change. */
export const CHART_COINS_KEY = ["chart", "instruments"] as const;

/** Every time here is in milliseconds since 1970, like `Date.now()`. */
export type History = { oldestOpenTime: number; newestOpenTime: number };

export type TradingPair = {
  symbol: string;
  baseAsset: string;
  quoteAsset: string;
  market: Market;
};

export const MARKET_NAMES: Record<Market, string> = {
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

export function tradingPairFrom(response: TradingPairResponse): TradingPair {
  return {
    symbol: response.symbol,
    baseAsset: response.base_asset,
    quoteAsset: response.quote_asset,
    market: response.market,
  };
}

export function historyFrom({
  oldest_open_time,
  newest_open_time,
}: Pick<
  InstrumentResponse,
  "oldest_open_time" | "newest_open_time"
>): History | null {
  if (oldest_open_time === null || newest_open_time === null) {
    return null;
  }
  return {
    oldestOpenTime: Date.parse(oldest_open_time),
    newestOpenTime: Date.parse(newest_open_time),
  };
}
