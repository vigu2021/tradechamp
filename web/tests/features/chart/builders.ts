import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Candle } from "@/features/chart/types";
import type { CandleResponse, Timeframe } from "@/lib/api/generated";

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

/** What our server sends of a coin's price: its last 15 minutes up to this one, which has this price. */
export function lastMinutes(newestMinute: number, close: string): Candle[] {
  const oldestMinute = newestMinute - 14 * MINUTE_MS;
  return [
    ...openTimes("1m", oldestMinute, newestMinute).map((openTime) =>
      candle(openTime, "200"),
    ),
    candle(newestMinute, close),
  ];
}
