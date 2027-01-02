import { useState } from "react";
import { Sheet } from "@/components/dialogs/sheet";
import { dayInputValue } from "@/features/chart/time-format";
import type { Timeframe } from "@/lib/api/generated";
import type { History } from "@/lib/coins";

type GoToDialogProps = {
  history: History;
  timeframe: Timeframe;
  /** Where the chart is now, to start from. */
  firstVisibleTime: number | null;
  onGo: (day: string) => void;
  onClose: () => void;
};

export function GoToDialog({
  history,
  timeframe,
  firstVisibleTime,
  onGo,
  onClose,
}: GoToDialogProps) {
  const oldestDay = dayInputValue(history.oldestOpenTime, timeframe);
  const newestDay = dayInputValue(history.newestOpenTime, timeframe);
  const [day, setDay] = useState(() => {
    const firstVisibleDay = dayInputValue(
      firstVisibleTime ?? history.newestOpenTime,
      timeframe,
    );
    // The first candle can open the day before the first saved minute.
    return firstVisibleDay < oldestDay ? oldestDay : firstVisibleDay;
  });

  return (
    <Sheet label="Go to" onClose={onClose} className="md:mr-4 md:ml-auto">
      <form
        className="p-4"
        onSubmit={(event) => {
          event.preventDefault();
          onGo(day);
          onClose();
        }}
      >
        <h2 className="mb-3 text-lg font-semibold">Go to</h2>
        <label className="mb-4 block text-sm text-soft">
          Date
          <input
            type="date"
            value={day}
            min={oldestDay}
            max={newestDay}
            required
            onChange={(event) => setDay(event.target.value)}
            className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-edge bg-page px-2.5 text-base text-ink"
          />
        </label>
        <button
          type="submit"
          className="min-h-11 w-full rounded-lg bg-accent font-bold text-accent-ink hover:bg-accent-hover"
        >
          Go
        </button>
      </form>
    </Sheet>
  );
}
