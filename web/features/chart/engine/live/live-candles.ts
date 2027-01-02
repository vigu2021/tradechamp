import { candleStart, MINUTE_MS } from "@/features/chart/timeframes";
import type { Candle } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

export type LiveStatus = "connecting" | "live" | "lost";

/** A coin's last minutes, oldest first. They are only drawn, never saved. */
export type LiveMinutes = { status: LiveStatus; minutes: readonly Candle[] };

/**
 * The saved candles, with the minutes our server hasn't saved yet added to the newest one or after it. `loadedUntil` is
 * the newest minute in the saved candles. On 5m, with 14:21 saved, 14:22 to 14:24 go into the candle of 14:20, and
 * 14:25 starts the next one.
 */
export function withLiveMinutes(
  savedCandles: readonly Candle[],
  minutes: readonly Candle[],
  loadedUntil: number,
  timeframe: Timeframe,
): readonly Candle[] {
  const candles = [...savedCandles];
  let nextMinute = loadedUntil + MINUTE_MS;
  for (const minute of minutes) {
    // After a hole, a candle would be missing trades without showing it.
    if (minute.openTime !== nextMinute) {
      continue;
    }

    const openTime = candleStart(minute.openTime, timeframe);
    const newestCandle = candles.at(-1);
    if (newestCandle?.openTime === openTime) {
      candles[candles.length - 1] = withMinute(newestCandle, minute);
    } else {
      candles.push(minute);
    }
    nextMinute += MINUTE_MS;
  }
  return candles;
}

function withMinute(candle: Candle, minute: Candle): Candle {
  const highest = minute.high > candle.high ? minute : candle;
  const lowest = minute.low < candle.low ? minute : candle;
  const volume = candle.volume + minute.volume;
  return {
    openTime: candle.openTime,
    open: candle.open,
    high: highest.high,
    low: lowest.low,
    close: minute.close,
    volume,
    exact: {
      open_time: candle.exact.open_time,
      open: candle.exact.open,
      high: highest.exact.high,
      low: lowest.exact.low,
      close: minute.exact.close,
      volume: String(volume),
    },
  };
}
