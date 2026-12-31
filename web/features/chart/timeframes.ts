import { Timeframe } from "@/lib/api/generated";

export const MINUTE_MS = 60_000;

/** Smallest first, in the order of the buttons. */
export const TIMEFRAMES = Timeframe.options;

type TimeframeRules = {
  lengthMs: number;
  /** One request. Daily candles are built from 1440 minutes each, so fewer of them keep the answer quick. */
  candlesPerBlock: number;
  /** Zooming out stops here. Daily candles may get thinner, so 5 years fit on a laptop. */
  minCandleWidth: number;
};

export const TIMEFRAME_RULES: Record<Timeframe, TimeframeRules> = {
  "1m": { lengthMs: MINUTE_MS, candlesPerBlock: 1000, minCandleWidth: 2 },
  "5m": { lengthMs: 5 * MINUTE_MS, candlesPerBlock: 1000, minCandleWidth: 2 },
  "15m": { lengthMs: 15 * MINUTE_MS, candlesPerBlock: 1000, minCandleWidth: 2 },
  "1h": { lengthMs: 60 * MINUTE_MS, candlesPerBlock: 1000, minCandleWidth: 2 },
  "4h": { lengthMs: 240 * MINUTE_MS, candlesPerBlock: 1000, minCandleWidth: 2 },
  "1d": {
    lengthMs: 1440 * MINUTE_MS,
    candlesPerBlock: 300,
    minCandleWidth: 0.5,
  },
};

/** When the candle holding this time opened. */
export function candleStart(time: number, timeframe: Timeframe): number {
  return time - (time % TIMEFRAME_RULES[timeframe].lengthMs);
}

/** Also counts the candles that start before the period or end after it. */
export function candleCountIn(
  start: number,
  end: number,
  timeframe: Timeframe,
): number {
  const { lengthMs } = TIMEFRAME_RULES[timeframe];
  return Math.ceil(end / lengthMs) - Math.floor(start / lengthMs);
}

/** `timeframe` if the period fits on a chart this wide, or else the smallest larger one that does, up to 1d. */
export function timeframeThatFits(
  timeframe: Timeframe,
  start: number,
  end: number,
  chartWidth: number,
): Timeframe {
  const largerOnes = TIMEFRAMES.slice(TIMEFRAMES.indexOf(timeframe));
  const fitting = largerOnes.find((candidate) => {
    const { minCandleWidth } = TIMEFRAME_RULES[candidate];
    return candleCountIn(start, end, candidate) * minCandleWidth <= chartWidth;
  });
  return fitting ?? "1d";
}
