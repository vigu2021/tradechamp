import { TIMEFRAME_RULES } from "@/features/market-data/chart/timeframes";
import type {
  Candle,
  Instrument,
  WatchedInstrument,
} from "@/features/market-data/types";
import type { CandleResponse, Timeframe } from "@/lib/api/generated";

export function instrument(changes: Partial<Instrument> = {}): Instrument {
  return {
    id: 1,
    symbol: "BTCUSDT",
    baseAsset: "BTC",
    quoteAsset: "USDT",
    market: "spot",
    history: {
      oldestOpenTime: Date.parse("2022-01-01T00:00Z"),
      newestOpenTime: Date.parse("2026-12-28T06:17Z"),
    },
    lastPrice: "48345.26",
    price24hAgo: "50000",
    ...changes,
  };
}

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

export function candleResponse(
  openTime: number,
  close = "101.5",
): CandleResponse {
  return {
    open_time: new Date(openTime).toISOString(),
    open: "100",
    high: "110",
    low: "90",
    close,
    volume: "12.5",
  };
}

export function candle(openTime: number, close = "101.5"): Candle {
  return {
    openTime,
    open: 100,
    high: 110,
    low: 90,
    close: Number(close),
    volume: 12.5,
    exact: candleResponse(openTime, close),
  };
}

/** The open times of every candle that starts from `start` up to, but not at, `end`. */
export function openTimes(
  timeframe: Timeframe,
  start: number,
  end: number,
): number[] {
  const { lengthMs } = TIMEFRAME_RULES[timeframe];
  const first = Math.ceil(start / lengthMs);
  const count = Math.max(0, Math.ceil(end / lengthMs) - first);
  return Array.from(
    { length: count },
    (_empty, index) => (first + index) * lengthMs,
  );
}
