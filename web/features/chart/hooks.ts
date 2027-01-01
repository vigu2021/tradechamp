import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import {
  type RefObject,
  useCallback,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { listInstruments } from "@/features/chart/api";
import {
  type ChartTarget,
  currentSearch,
  subscribeToAddress,
  writeAddress,
} from "@/features/chart/chart-address";
import {
  CandleChart,
  type ChartSnapshot,
  type ChartView,
  EMPTY_SNAPSHOT,
} from "@/features/chart/engine/candle-chart";
import { ChartCanvas } from "@/features/chart/engine/canvas/chart-canvas";
import { MINUTE_MS } from "@/features/chart/timeframes";
import type { Instrument } from "@/features/chart/types";
import { CHART_COINS_KEY } from "@/lib/coins";

const subscribeToNothing = () => () => {};

const INSTRUMENTS_REFRESH_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;

/**
 * The coins, asked for again every minute: a newer `history` is how the chart knows that live candles were saved. Also
 * how it notices an added or removed coin, and that the login ended.
 */
export function useInstruments() {
  return useQuery({
    queryKey: CHART_COINS_KEY,
    queryFn: ({ signal }) => listInstruments(signal),
    // Without a list yet, asking again would swap the error message and its "Try again" for "Loading..." each time.
    refetchInterval: ({ state }) =>
      state.data ? INSTRUMENTS_REFRESH_MS : false,
    // A new object each time, even if nothing changed: that is what lets the chart try again after a failed update.
    structuralSharing: false,
  });
}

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

/**
 * Keeps the chart and the address in step, both ways: a new address changes the chart, and moving the chart changes the
 * address. Returns how to open something else. `search` is the address `target` was read from.
 */
export function useChartAddress(
  chart: CandleChart | null,
  target: ChartTarget,
  search: string,
) {
  const writtenAddress = useRef<string | null>(null);
  const status = useChartValue(chart, "status");
  const restingLeftEdgeTime = useChartValue(chart, "restingLeftEdgeTime");

  function write(view: ChartView, step: "new step for Back" | "same step") {
    writeAddress(view, step);
    writtenAddress.current = currentSearch();
  }

  /** Shows it at once. The address follows, and brings the chart back here on Back or a reload. */
  function open(view: ChartView, step: "new step for Back" | "same step") {
    write(view, step);
    void chart?.show(view);
  }

  // The address changed.
  const showTarget = useEffectEvent((newSearch: string) => {
    const isOwnChange = newSearch === writtenAddress.current;
    const isPageLeft = currentSearch() === null;
    if (!isPageLeft && (!chart?.shownView || !isOwnChange)) {
      open(target, "same step");
    }
  });
  useEffect(() => {
    if (chart) {
      showTarget(search);
    }
  }, [chart, search]);

  // The coin got its first candles.
  const hasCandles = target.instrument.history !== null;
  const showFirstCandles = useEffectEvent(() => {
    if (!chart?.shownView) {
      open(target, "same step");
    }
  });
  useEffect(() => {
    if (chart && hasCandles) {
      showFirstCandles();
    }
  }, [chart, hasCandles]);

  // The chart shows something else, or was moved and now stands still.
  const writeShown = useEffectEvent((leftEdge: number | null) => {
    const shownView = chart?.shownView;
    // After Back, the address already belongs to another view, which the chart is about to show.
    const isAddressOurs = currentSearch() === writtenAddress.current;
    if (shownView && isAddressOurs) {
      write({ ...shownView, leftEdgeTime: leftEdge }, "same step");
    }
  });
  useEffect(() => {
    if (status === "ready") {
      writeShown(restingLeftEdgeTime);
    }
  }, [status, restingLeftEdgeTime]);

  return open;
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

/** The coin's last known price, wherever the chart is, or null for a coin without candles. */
export function useNewestPrice(
  chart: CandleChart | null,
  { id, history, lastPrice, price24hAgo }: Instrument,
): { price: string; price24hAgo: string | null; isLive: boolean } | null {
  const livePrice = useChartValue(chart, "livePrice");
  if (history === null || lastPrice === null) {
    return null;
  }

  const savedUntil = history.newestOpenTime + MINUTE_MS;
  // `price24hAgo` is a day before our newest saved candle. If that one is old, it isn't 24 hours ago any more.
  const isSavedPriceRecent = Date.now() - savedUntil <= HOUR_MS;
  const recentPrice24hAgo = isSavedPriceRecent ? price24hAgo : null;
  const isLivePriceNewest =
    livePrice?.instrumentId === id &&
    (livePrice.isLive || livePrice.knownUntil > savedUntil);
  if (!isLivePriceNewest) {
    return {
      price: lastPrice,
      price24hAgo: recentPrice24hAgo,
      isLive: false,
    };
  }

  return {
    price: livePrice.price,
    price24hAgo: recentPrice24hAgo,
    isLive: livePrice.isLive,
  };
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
