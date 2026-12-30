import { MINUTE_MS } from "@/features/market-data/chart/timeframes";
import type { Instrument } from "@/features/market-data/types";
import { Market, Timeframe } from "@/lib/api/generated";

export const DEFAULT_TIMEFRAME: Timeframe = "1h";
const CHART_PATH = "/chart";
const LAST_CHART_KEY = "tradechamp.last-chart";

/** What the address says to show. Null where it says nothing, or something we can't read. */
export type ChartAddress = {
  symbol: string | null;
  market: Market;
  timeframe: Timeframe | null;
  leftEdgeTime: number | null;
};

export type ChartTarget = {
  instrument: Instrument;
  timeframe: Timeframe;
  leftEdgeTime: number | null;
};

/** `?coin=BTCUSDT&market=spot&timeframe=1h&from=2024-08-05T00:00Z` */
export function readAddress(params: URLSearchParams): ChartAddress {
  const from = Date.parse(params.get("from") ?? "");
  return {
    symbol: params.get("coin")?.trim().toUpperCase() || null,
    market: Market.safeParse(params.get("market")).data ?? "spot",
    timeframe: Timeframe.safeParse(params.get("timeframe")).data ?? null,
    // Whole minutes, as `addressText` writes them.
    leftEdgeTime: Number.isNaN(from) ? null : from - (from % MINUTE_MS),
  };
}

export function addressText(
  { symbol, market }: Pick<Instrument, "symbol" | "market">,
  timeframe: Timeframe,
  leftEdgeTime: number | null,
): string {
  const params = new URLSearchParams({ coin: symbol, market, timeframe });
  if (leftEdgeTime !== null) {
    params.set("from", `${new Date(leftEdgeTime).toISOString().slice(0, 16)}Z`);
  }
  // A colon needs no escaping here, and the time is easier to read with it.
  return `?${params.toString().replaceAll("%3A", ":")}`;
}

/**
 * The chart to show, or null if we don't have the coin in the address. Without a coin there, it is the last chart, or
 * else the first spot coin. A coin that is gone from the list stays open if it is the one in `openInstrument`.
 */
export function findChart(
  address: ChartAddress,
  instruments: Instrument[],
  lastAddress: ChartAddress | null,
  openInstrument: Instrument | null,
): ChartTarget | null {
  if (address.symbol !== null) {
    const knownInstruments = openInstrument
      ? [...instruments, openInstrument]
      : instruments;
    return chartOf(instrumentAt(address, knownInstruments), address);
  }

  const lastInstrument = lastAddress
    ? instrumentAt(lastAddress, instruments)
    : undefined;
  const instrument =
    lastInstrument ??
    instruments.find(({ market }) => market === "spot") ??
    instruments[0];
  const timeframe = address.timeframe ?? lastAddress?.timeframe ?? null;
  return chartOf(instrument, { ...address, timeframe });
}

const addressListeners = new Set<() => void>();

/** The page's part of the browser's address, or null once the browser went to another page. */
export function currentSearch(): string | null {
  const { pathname, search } = window.location;
  return pathname === CHART_PATH ? search : null;
}

export function subscribeToAddress(listener: () => void): () => void {
  addressListeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    addressListeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

/** Changes the address without asking the server for the page again. Does nothing once the page was left. */
export function writeAddress(
  { instrument, timeframe, leftEdgeTime }: ChartTarget,
  step: "new step for Back" | "same step",
): void {
  rememberChart(instrument, timeframe);
  const text = addressText(instrument, timeframe, leftEdgeTime);
  const search = currentSearch();
  if (search === null || search === text) {
    return;
  }

  if (step === "new step for Back") {
    window.history.pushState(null, "", text);
  } else {
    window.history.replaceState(null, "", text);
  }
  for (const listener of addressListeners) {
    listener();
  }
}

export function lastChartAddress(): ChartAddress | null {
  try {
    const lastChart = localStorage.getItem(LAST_CHART_KEY);
    return lastChart ? readAddress(new URLSearchParams(lastChart)) : null;
  } catch {
    return null;
  }
}

function rememberChart(instrument: Instrument, timeframe: Timeframe): void {
  try {
    localStorage.setItem(
      LAST_CHART_KEY,
      addressText(instrument, timeframe, null),
    );
  } catch {
    // Storage can be full or switched off: next time the page then opens the first coin.
  }
}

function chartOf(
  instrument: Instrument | undefined,
  { timeframe, leftEdgeTime }: ChartAddress,
): ChartTarget | null {
  return instrument
    ? {
        instrument,
        timeframe: timeframe ?? DEFAULT_TIMEFRAME,
        leftEdgeTime,
      }
    : null;
}

function instrumentAt(
  address: ChartAddress,
  instruments: Instrument[],
): Instrument | undefined {
  return instruments.find(
    ({ symbol, market }) =>
      symbol === address.symbol && market === address.market,
  );
}
