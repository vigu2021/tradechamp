import type { WatchedInstrument } from "@/features/watchlist/types";
import type { WatchStatus } from "@/lib/api/generated";

const MINUTE_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;
const DAY_MS = 24 * HOUR_MS;

const STATUS_LABELS: Record<WatchStatus, string> = {
  waiting: "Waiting",
  loading: "Loading",
  up_to_date: "Up to date",
  behind: "Behind",
  not_trading: "Not trading",
  failed: "Problem, trying again",
  not_updating: "Not updating",
};

/** "Loading, 40%" */
export function statusLabel({
  status,
  loadedPercent,
}: WatchedInstrument): string {
  const label = STATUS_LABELS[status];
  return status === "loading" ? `${label}, ${loadedPercent}%` : label;
}

/** The line under the status, such as "Updated 2 minutes ago". */
export function statusDetail(
  { status, history }: WatchedInstrument,
  now: number,
): string | null {
  if (status === "waiting") {
    return "Starts within a minute";
  }
  if (status === "loading") {
    return "Chart opens when done";
  }
  if (!history) {
    return null;
  }
  if (status === "not_trading") {
    return `Prices kept to ${formatMonth(history.newestOpenTime)}`;
  }

  // A minute's last price is from its end.
  return `Updated ${formatAge(now - history.newestOpenTime - MINUTE_MS)}`;
}

/** "Dec 2021" */
export function formatMonth(time: number): string {
  return new Intl.DateTimeFormat("en-GB", {
    month: "short",
    year: "numeric",
  }).format(time);
}

function formatAge(age: number): string {
  if (age < MINUTE_MS) {
    return "just now";
  }

  const formatter = new Intl.RelativeTimeFormat("en-GB");
  if (age < HOUR_MS) {
    return formatter.format(-Math.floor(age / MINUTE_MS), "minute");
  }
  if (age < DAY_MS) {
    return formatter.format(-Math.floor(age / HOUR_MS), "hour");
  }
  return formatter.format(-Math.floor(age / DAY_MS), "day");
}
