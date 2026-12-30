import type { CandleResponse, Market } from "@/lib/api/generated";

/** Every time in this feature is in milliseconds since 1970, like `Date.now()`. */
export type History = { oldestOpenTime: number; newestOpenTime: number };

export type Instrument = {
  id: number;
  symbol: string;
  baseAsset: string;
  quoteAsset: string;
  market: Market;
  history: History | null;
  lastPrice: string | null;
  price24hAgo: string | null;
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
