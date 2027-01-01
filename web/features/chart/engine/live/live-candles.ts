import type { BinanceCandle } from "@/features/chart/binance";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Candle } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

export type LiveStatus = "connecting" | "live" | "lost";

/** What Binance sent for one chart. It is only drawn, never saved. */
export type LiveCandles = {
  status: LiveStatus;
  /** Oldest first, without a hole since `coveredFrom`. */
  candles: readonly BinanceCandle[];
  coveredFrom: number;
  /** They hold every trade up to this moment. */
  knownUntil: number;
};

export const NO_LIVE_CANDLES: LiveCandles = {
  status: "connecting",
  candles: [],
  coveredFrom: Number.POSITIVE_INFINITY,
  knownUntil: 0,
};

/** Adds candles, or newer versions of ones already there. A version with fewer trades is an older one. */
export function withNewerVersions(
  candles: readonly BinanceCandle[],
  newCandles: readonly BinanceCandle[],
): BinanceCandle[] {
  const candlesByOpenTime = new Map(
    candles.map((candle) => [candle.openTime, candle]),
  );
  for (const candle of newCandles) {
    const knownCandle = candlesByOpenTime.get(candle.openTime);
    if (!knownCandle || candle.tradeCount >= knownCandle.tradeCount) {
      candlesByOpenTime.set(candle.openTime, candle);
    }
  }
  return [...candlesByOpenTime.values()].sort(
    (a, b) => a.openTime - b.openTime,
  );
}

/**
 * The saved candles, and after them the live ones. A candle comes from our server once all its minutes are saved, and
 * until then from Binance, unless the connection was lost and our server knows more by now.
 */
export function withLiveCandles(
  savedCandles: readonly Candle[],
  live: LiveCandles,
  newestSavedMinute: number,
  timeframe: Timeframe,
): readonly Candle[] {
  const savedUntil = newestSavedMinute + MINUTE_MS;
  const isHoleBetween = live.coveredFrom > savedUntil;
  const isServerAhead = live.status !== "live" && live.knownUntil <= savedUntil;
  if (isHoleBetween || isServerAhead) {
    return savedCandles;
  }

  const { lengthMs } = TIMEFRAME_RULES[timeframe];
  const unsavedCandles = live.candles.filter(
    ({ openTime }) => openTime + lengthMs > savedUntil,
  );
  const [firstUnsavedCandle] = unsavedCandles;
  if (!firstUnsavedCandle) {
    return savedCandles;
  }

  const candlesBefore = savedCandles.filter(
    ({ openTime }) => openTime < firstUnsavedCandle.openTime,
  );
  return [...candlesBefore, ...unsavedCandles];
}
