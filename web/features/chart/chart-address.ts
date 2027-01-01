import type { Instrument } from "@/features/chart/types";
import { Market, Timeframe } from "@/lib/api/generated";

export const DEFAULT_TIMEFRAME: Timeframe = "1h";
const CHART_PATH = "/chart";
const LAST_ADDRESS_KEY = "tradechamp.last-chart";
const addressListeners = new Set<() => void>();

/** What the address says to show. Null where it says nothing, or something we can't read. */
export type ChartAddress = {
  symbol: string | null;
  market: Market;
  timeframe: Timeframe | null;
};

export type ChartTarget = {
  instrument: Instrument;
  timeframe: Timeframe;
};

/** `?coin=BTCUSDT&market=perp&timeframe=1h` */
export function readAddress(params: URLSearchParams): ChartAddress {
  return {
    symbol: params.get("coin")?.trim().toUpperCase() || null,
    market: Market.safeParse(params.get("market")).data ?? "perp",
    timeframe: Timeframe.safeParse(params.get("timeframe")).data ?? null,
  };
}

export function addressText(
  { symbol, market }: Pick<Instrument, "symbol" | "market">,
  timeframe: Timeframe,
): string {
  return `?${new URLSearchParams({ coin: symbol, market, timeframe })}`;
}

/**
 * The chart to show. If `currentAddress` has no coin, or no timeframe we can read, that part comes from `lastAddress`, or
 * else it is the first coin and 1h. A coin we don't have gives null instead, so nobody takes another coin for it.
 */
export function findChart(
  currentAddress: ChartAddress,
  instruments: Instrument[],
  lastAddress: ChartAddress | null,
): ChartTarget | null {
  let instrument: Instrument | undefined;
  if (currentAddress.symbol) {
    instrument = findInstrument(currentAddress, instruments);
  } else {
    instrument = findInstrument(lastAddress, instruments) ?? instruments[0];
  }
  if (!instrument) {
    return null;
  }

  return {
    instrument,
    timeframe:
      currentAddress.timeframe ?? lastAddress?.timeframe ?? DEFAULT_TIMEFRAME,
  };
}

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
  { instrument, timeframe }: ChartTarget,
  step: "new step for Back" | "same step",
): void {
  saveLastAddress(instrument, timeframe);
  const text = addressText(instrument, timeframe);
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

export function loadLastAddress(): ChartAddress | null {
  try {
    const lastSearch = localStorage.getItem(LAST_ADDRESS_KEY);
    return lastSearch ? readAddress(new URLSearchParams(lastSearch)) : null;
  } catch {
    return null;
  }
}

function saveLastAddress(instrument: Instrument, timeframe: Timeframe): void {
  try {
    localStorage.setItem(LAST_ADDRESS_KEY, addressText(instrument, timeframe));
  } catch {
    // Storage can be full or switched off: next time the page then opens the first coin.
  }
}

function findInstrument(
  address: ChartAddress | null,
  instruments: Instrument[],
): Instrument | undefined {
  return instruments.find(
    ({ symbol, market }) =>
      symbol === address?.symbol && market === address.market,
  );
}
