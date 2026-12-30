import type { CandleResponse, Market, WatchStatus } from "@/lib/api/generated";

/** Every time in this feature is in milliseconds since 1970, like `Date.now()`. */
export type History = { oldestOpenTime: number; newestOpenTime: number };

export type TradingPair = {
  symbol: string;
  baseAsset: string;
  quoteAsset: string;
  market: Market;
};

export type Instrument = TradingPair & {
  id: number;
  history: History | null;
  lastPrice: string | null;
  price24hAgo: string | null;
};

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

/** The numbers are for drawing. `exact` has the API's text, for showing. */
export type Candle = {
  openTime: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  exact: CandleResponse;
};
