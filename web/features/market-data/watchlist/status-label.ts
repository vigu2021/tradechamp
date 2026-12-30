import type { WatchedInstrument } from "@/features/market-data/types";

/** "Loading, 40%". Times are in the viewer's own time. */
export function statusLabel(
  { status, loadedPercent, history }: WatchedInstrument,
  now: number,
): string {
  const newestPrice = history && formatTime(history.newestOpenTime, now);

  switch (status) {
    case "waiting":
      return "Waiting to load";
    case "loading":
      return `Loading, ${loadedPercent}%`;
    case "up_to_date":
      return "Up to date";
    case "behind":
      return `Behind, newest price ${newestPrice}`;
    case "not_trading":
      return "Not trading on Binance";
    case "failed":
      return newestPrice
        ? `Problem, trying again. Newest price ${newestPrice}`
        : "Problem, trying again";
    case "not_updating":
      return "Not updating: the worker isn't responding";
  }
}

/** "Since Dec 2021" */
export function historyLabel({ history }: WatchedInstrument): string | null {
  if (!history) {
    return null;
  }
  const month = format(history.oldestOpenTime, {
    month: "short",
    year: "numeric",
  });
  return `Since ${month}`;
}

/** "14:05", or "28 Dec 2026, 14:05" if that wasn't today. */
function formatTime(time: number, now: number): string {
  const clock = format(time, { hour: "2-digit", minute: "2-digit" });
  const [day, today] = [time, now].map((moment) =>
    format(moment, { day: "numeric", month: "short", year: "numeric" }),
  );
  return day === today ? clock : `${day}, ${clock}`;
}

function format(time: number, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-GB", options).format(time);
}
