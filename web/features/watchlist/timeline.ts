import type { WatchedInstrument } from "@/features/watchlist/types";
import type { History } from "@/lib/coins";

/** Every coin's bar runs on the same one, so their histories can be compared. */
export type Timeline = { start: number; end: number };

/** A stretch of the timeline, in percent of its width. */
export type TimelineStretch = { left: number; width: number };

const FIRST_LOAD_YEARS = 5;
// The start and "Now" have their own labels at the ends, and need this much room on a phone.
const FIRST_YEAR_PERCENT = 18;
const LAST_YEAR_PERCENT = 82;

/** From the oldest price of any coin until now. */
export function coinTimeline(
  coins: WatchedInstrument[],
  now: number,
): Timeline {
  const oldestOpenTimes = coins.flatMap(({ history }) =>
    history ? [history.oldestOpenTime] : [],
  );
  if (oldestOpenTimes.length === 0) {
    const start = new Date(now);
    start.setFullYear(start.getFullYear() - FIRST_LOAD_YEARS);
    return { start: start.getTime(), end: now };
  }
  return { start: Math.min(...oldestOpenTimes), end: now };
}

export function historyStretch(
  { oldestOpenTime, newestOpenTime }: History,
  timeline: Timeline,
): TimelineStretch {
  const left = percentOf(oldestOpenTime, timeline);
  return { left, width: percentOf(newestOpenTime, timeline) - left };
}

/** Where each year starts, without those too close to the ends to label. */
export function yearMarks(
  timeline: Timeline,
): { year: number; left: number }[] {
  const firstYear = new Date(timeline.start).getFullYear() + 1;
  const lastYear = new Date(timeline.end).getFullYear();
  const years = Array.from(
    { length: Math.max(lastYear - firstYear + 1, 0) },
    (_empty, index) => firstYear + index,
  );
  return years
    .map((year) => ({
      year,
      left: percentOf(new Date(year, 0).getTime(), timeline),
    }))
    .filter(
      ({ left }) => left >= FIRST_YEAR_PERCENT && left <= LAST_YEAR_PERCENT,
    );
}

/** Kept between 0 and 100, since this computer's clock can differ from the server's. */
function percentOf(time: number, { start, end }: Timeline): number {
  const percent = (100 * (time - start)) / Math.max(end - start, 1);
  return Math.min(Math.max(percent, 0), 100);
}
