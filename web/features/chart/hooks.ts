import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import {
  type RefObject,
  useCallback,
  useContext,
  useEffect,
  useEffectEvent,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { listInstruments } from "@/features/chart/api";
import {
  currentAddressText,
  subscribeToAddress,
} from "@/features/chart/chart-address";
import {
  CandleChart,
  type ChartSnapshot,
  EMPTY_SNAPSHOT,
} from "@/features/chart/engine/candle-chart";
import { ChartCanvas } from "@/features/chart/engine/canvas/chart-canvas";
import { LiveSocketContext } from "@/features/chart/live-socket-context";
import { type ChartActions, findShortcut } from "@/features/chart/shortcuts";
import { MINUTE_MS } from "@/features/chart/timeframes";
import type { Instrument } from "@/features/chart/types";
import { CHART_COINS_KEY } from "@/lib/coins";

const subscribeToNothing = () => () => {};

const HOUR_MS = 60 * MINUTE_MS;

/**
 * The coins. Asked for once: after that, `LiveSocketProvider` puts every new list here. A newer `history` is how the
 * chart knows that live candles were saved.
 */
export function useInstruments() {
  return useQuery({
    queryKey: CHART_COINS_KEY,
    queryFn: ({ signal }) => listInstruments(signal),
    refetchOnWindowFocus: false,
    // A new object each time, even if nothing changed: that is what lets the chart try again after a failed update.
    structuralSharing: false,
  });
}

/** A chart filling the container, or null before it and the page's websocket are there. */
export function useCandleChart(
  containerRef: RefObject<HTMLElement | null>,
): CandleChart | null {
  const queryClient = useQueryClient();
  const liveSocket = useContext(LiveSocketContext);
  const [chart, setChart] = useState<CandleChart | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !liveSocket) {
      return;
    }

    const newChart = new CandleChart(
      (events) => new ChartCanvas(container, events),
      queryClient,
      liveSocket,
    );
    setChart(newChart);
    return () => {
      newChart.destroy();
      setChart(null);
    };
  }, [containerRef, queryClient, liveSocket]);

  return chart;
}

/** Runs the chart's shortcuts for as long as the component is on the page. */
export function useShortcuts(actions: ChartActions): void {
  const isOurKey = useRef(false);

  const onKeyDown = useEffectEvent((event: KeyboardEvent) => {
    const shortcut = findShortcut(event);

    // A held key stays ours: "/" would go on typing in the search box it just opened.
    if (!event.repeat) {
      isOurKey.current = shortcut !== undefined;
    }
    if (!isOurKey.current) {
      return;
    }
    event.preventDefault();

    if (!shortcut) {
      return;
    }
    if (!event.repeat || shortcut.canRepeat) {
      shortcut.run(actions);
    }
  });

  useEffect(() => {
    const listener = (event: KeyboardEvent) => onKeyDown(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);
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
  const coinLivePrice = livePrice?.instrumentId === id ? livePrice : null;
  const isLivePriceNewest =
    coinLivePrice !== null && coinLivePrice.minute > history.newestOpenTime;
  return {
    price: isLivePriceNewest ? coinLivePrice.price : lastPrice,
    price24hAgo: isSavedPriceRecent ? price24hAgo : null,
    // Also for a quiet coin, whose newest minute is already saved.
    isLive: coinLivePrice?.isLive ?? false,
  };
}

/**
 * The part of the address after "?". It is read from the browser: Next.js reports a change a little later, and by then
 * the chart can already be somewhere else. Links and the server go through Next.js.
 */
export function useAddressText(): string {
  const reportedAddressText = `?${useSearchParams().toString()}`;
  return useSyncExternalStore(
    subscribeToAddress,
    () => currentAddressText() ?? reportedAddressText,
    () => reportedAddressText,
  );
}
