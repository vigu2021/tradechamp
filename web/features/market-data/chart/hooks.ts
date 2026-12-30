import { useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import {
  type RefObject,
  useCallback,
  useEffect,
  useState,
  useSyncExternalStore,
} from "react";
import {
  currentSearch,
  subscribeToAddress,
} from "@/features/market-data/chart/chart-address";
import {
  CandleChart,
  type ChartSnapshot,
  EMPTY_SNAPSHOT,
} from "@/features/market-data/chart/engine/candle-chart";
import { ChartCanvas } from "@/features/market-data/chart/engine/chart-canvas";

const subscribeToNothing = () => () => {};

/** A chart filling the container, or null before it is there. */
export function useCandleChart(
  containerRef: RefObject<HTMLElement | null>,
): CandleChart | null {
  const queryClient = useQueryClient();
  const [chart, setChart] = useState<CandleChart | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }

    const newChart = new CandleChart(
      (events) => new ChartCanvas(container, events),
      queryClient,
    );
    setChart(newChart);
    return () => {
      newChart.destroy();
      setChart(null);
    };
  }, [containerRef, queryClient]);

  return chart;
}

/** One value of the chart's state. The component renders again only when that value changes. */
export function useChartValue<Key extends keyof ChartSnapshot>(
  chart: CandleChart | null,
  key: Key,
): ChartSnapshot[Key] {
  const getValue = useCallback(
    () => (chart?.getSnapshot() ?? EMPTY_SNAPSHOT)[key],
    [chart, key],
  );
  return useSyncExternalStore(
    chart?.subscribe ?? subscribeToNothing,
    getValue,
    getValue,
  );
}

/**
 * The part of the address after "?". It is read from the browser: Next.js reports a change a little later, and by then
 * the chart can already be somewhere else. Links and the server go through Next.js.
 */
export function useChartSearch(): string {
  const reportedSearch = `?${useSearchParams().toString()}`;
  return useSyncExternalStore(
    subscribeToAddress,
    () => currentSearch() ?? reportedSearch,
    () => reportedSearch,
  );
}
