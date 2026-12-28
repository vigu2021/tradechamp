import type { Timeframe } from "@/lib/api/generated";

/** Daily candles are UTC days, so only their dates are shown, in UTC. Everything else is in the viewer's own time. */
export function timeZoneOf(timeframe: Timeframe): "UTC" | undefined {
  return timeframe === "1d" ? "UTC" : undefined;
}

/** "Mon 5 Aug 2024 13:15", or without the time for 1d. */
export function formatCandleTime(time: number, timeframe: Timeframe): string {
  const day = formatDay(time, timeframe);
  return timeframe === "1d" ? day : `${day} ${formatClock(time)}`;
}

/** "Mon 5 Aug 2024". */
export function formatDay(time: number, timeframe: Timeframe): string {
  return format(time, timeframe, {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).replace(",", "");
}

/** "13:15", in the viewer's own time. */
export function formatClock(time: number): string {
  return format(time, "1m", { hour: "2-digit", minute: "2-digit" });
}

/** The parts the time axis writes: "2024", "Aug" and "5". */
export function formatDayPart(
  time: number,
  timeframe: Timeframe,
  part: "year" | "month" | "day",
): string {
  const length = part === "month" ? "short" : "numeric";
  return format(time, timeframe, { [part]: length });
}

/** The value of a date field: "2024-08-05". */
export function dayInputValue(time: number, timeframe: Timeframe): string {
  const day = new Date(time);
  return timeframe === "1d"
    ? day.toISOString().slice(0, 10)
    : [
        String(day.getFullYear()).padStart(4, "0"),
        String(day.getMonth() + 1).padStart(2, "0"),
        String(day.getDate()).padStart(2, "0"),
      ].join("-");
}

/** When the day in a date field starts, or null if the field is empty or half filled in. */
export function startOfDay(
  dayInput: string,
  timeframe: Timeframe,
): number | null {
  const start = Date.parse(`${dayInput}T00:00${timeframe === "1d" ? "Z" : ""}`);
  return Number.isNaN(start) ? null : start;
}

function format(
  time: number,
  timeframe: Timeframe,
  options: Intl.DateTimeFormatOptions,
): string {
  return new Intl.DateTimeFormat("en-GB", {
    ...options,
    timeZone: timeZoneOf(timeframe),
  }).format(time);
}
