"use client";

import { useState } from "react";
import { Sheet } from "@/components/dialogs/sheet";
import { dayInputValue } from "@/features/market-data/chart/time-format";
import type { History } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

export type ChosenDays = { fromDay: string; toDay: string };

type GoToDialogProps = {
  history: History;
  timeframe: Timeframe;
  /** Where the chart is now, to start from. */
  firstVisibleTime: number | null;
  onGo: (days: ChosenDays) => void;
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
  const [fromDay, setFromDay] = useState(() => {
    const firstVisibleDay = dayInputValue(
      firstVisibleTime ?? history.newestOpenTime,
      timeframe,
    );
    // The first candle can open the day before the first saved minute.
    return firstVisibleDay < oldestDay ? oldestDay : firstVisibleDay;
  });
  const [toDay, setToDay] = useState("");

  return (
    <Sheet label="Go to" onClose={onClose} className="md:mr-4 md:ml-auto">
      <form
        className="p-4"
        onSubmit={(event) => {
          event.preventDefault();
          onGo({ fromDay, toDay });
          onClose();
        }}
      >
        <h2 className="mb-3 text-lg font-semibold">Go to</h2>
        <div className="mb-4 grid grid-cols-2 gap-3">
          <DayField
            label="From"
            value={fromDay}
            min={oldestDay}
            max={newestDay}
            isRequired
            onChange={setFromDay}
          />
          <DayField
            label="To (optional)"
            value={toDay}
            min={fromDay || oldestDay}
            max={newestDay}
            onChange={setToDay}
          />
        </div>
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

type DayFieldProps = {
  label: string;
  value: string;
  min: string;
  max: string;
  isRequired?: boolean;
  onChange: (day: string) => void;
};

function DayField({
  label,
  value,
  min,
  max,
  isRequired = false,
  onChange,
}: DayFieldProps) {
  return (
    <label className="text-sm text-soft">
      {label}
      <input
        type="date"
        value={value}
        min={min}
        max={max}
        required={isRequired}
        onChange={(event) => onChange(event.target.value)}
        className="mt-1 min-h-11 w-full min-w-0 rounded-lg border border-edge bg-page px-2.5 text-base text-ink"
      />
    </label>
  );
}
