import type { CandleResponse } from "@/lib/api/generated";
import type { History, TradingPair } from "@/lib/coins";

export type Instrument = TradingPair & {
  id: number;
  /** Whether Binance still trades it, as our server last saw. */
  isTrading: boolean;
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
