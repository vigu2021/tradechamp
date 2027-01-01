import { type RefObject, useEffect, useEffectEvent } from "react";
import type { CandleChart } from "@/features/chart/engine/candle-chart";
import { TIMEFRAMES } from "@/features/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

type ChartKeysOptions = {
  chart: CandleChart | null;
  plotRef: RefObject<HTMLElement | null>;
  isDialogOpen: boolean;
  onTimeframe: (timeframe: Timeframe) => void;
  onOpenPicker: () => void;
  onReset: () => void;
};

/** The keyboard shortcuts: 1 to 6 for a timeframe, "/" for the coins, Alt+R to reset, and the chart's own keys. */
export function useChartKeys({
  chart,
  plotRef,
  isDialogOpen,
  onTimeframe,
  onOpenPicker,
  onReset,
}: ChartKeysOptions): void {
  const handleKey = useEffectEvent((event: KeyboardEvent) => {
    if (isResetShortcut(event) && !isDialogOpen) {
      event.preventDefault();
      onReset();
      return;
    }

    const isForChart =
      event.target === document.body || event.target === plotRef.current;
    if (!isForChart || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }

    const timeframeOfKey = TIMEFRAMES[Number(event.key) - 1];
    if (timeframeOfKey) {
      onTimeframe(timeframeOfKey);
    } else if (event.key === "/") {
      onOpenPicker();
    } else if (!chart?.handleKey(event.key)) {
      return;
    }
    event.preventDefault();
  });

  useEffect(() => {
    const listener = (event: KeyboardEvent) => handleKey(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
}

/** By its place on the keyboard: on a Mac, Alt changes the letter. */
function isResetShortcut(event: KeyboardEvent): boolean {
  return (
    event.code === "KeyR" &&
    event.altKey &&
    !event.ctrlKey &&
    !event.metaKey &&
    !event.shiftKey
  );
}
