import { startOfDay } from "@/features/market-data/chart/time-format";
import { timeframeThatFits } from "@/features/market-data/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

const DAY_AND_A_HALF_MS = 36 * 60 * 60_000;
/** In pixels, for three more digits: higher prices make the price axis wider, and the candles' part narrower. */
const ROOM_FOR_HIGHER_PRICES = 24;

export type Period = {
  timeframe: Timeframe;
  leftEdgeTime: number;
  rightEdgeTime: number | null;
};

/**
 * What "Go to" opens: from the start of the first day to the end of the last, on a timeframe where that fits.
 * Null if a date can't be read.
 */
export function goToPeriod(
  { fromDay, toDay }: { fromDay: string; toDay: string },
  timeframe: Timeframe,
  chartWidth: number,
): Period | null {
  const period = periodOn(timeframe, fromDay, toDay);
  if (!period?.rightEdgeTime) {
    return period;
  }

  const fittingTimeframe = timeframeThatFits(
    timeframe,
    period.leftEdgeTime,
    period.rightEdgeTime,
    chartWidth - ROOM_FOR_HIGHER_PRICES,
  );
  // The same dates again, since on 1d they are UTC days.
  return periodOn(fittingTimeframe, fromDay, toDay);
}

function periodOn(
  timeframe: Timeframe,
  fromDay: string,
  toDay: string,
): Period | null {
  const leftEdgeTime = startOfDay(fromDay, timeframe);
  if (leftEdgeTime === null) {
    return null;
  }
  return { timeframe, leftEdgeTime, rightEdgeTime: endOfDay(toDay, timeframe) };
}

function endOfDay(day: string, timeframe: Timeframe): number | null {
  const start = startOfDay(day, timeframe);
  if (start === null) {
    return null;
  }

  // A day can be 23 or 25 hours long, so step into the next one and take its date.
  const nextDay = new Date(start + DAY_AND_A_HALF_MS);
  return timeframe === "1d"
    ? nextDay.setUTCHours(0, 0, 0, 0)
    : nextDay.setHours(0, 0, 0, 0);
}
