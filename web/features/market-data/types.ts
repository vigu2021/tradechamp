import type { CandleResponse, Market } from "@/lib/api/generated";

/** Every time in this feature is in milliseconds since 1970, like `Date.now()`. */
export type History = { oldestOpenTime: number; newestOpenTime: number };

export type Instrument = {
  id: number;
  symbol: string;
  market: Market;
  /** Null while it has no candles. */
  history: History | null;
  /** The API's exact text. */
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
