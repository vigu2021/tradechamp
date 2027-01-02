import type { Instrument } from "@/features/chart/types";
import { Market, Timeframe } from "@/lib/api/generated";

const DEFAULT_TIMEFRAME: Timeframe = "1h";
const CHART_PATH = "/chart";
const LAST_ADDRESS_KEY = "tradechamp.last-chart";
const addressListeners = new Set<() => void>();

/** What the address says to show. Null where it says nothing, or something we can't read. */
type ChartAddress = {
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
    timeframe: findTimeframe(currentAddress, lastAddress),
  };
}

export function findTimeframe(
  currentAddress: ChartAddress,
  lastAddress: ChartAddress | null,
): Timeframe {
  return (
    currentAddress.timeframe ?? lastAddress?.timeframe ?? DEFAULT_TIMEFRAME
  );
}

/** The part of the browser's address after "/chart", or null once the browser went to another page. */
export function currentAddressText(): string | null {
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

/**
 * Changes the address without asking the server for the page again. Does nothing once the page was left.
 *
 * "push" adds a step, so Back returns to the address before. "replace" adds none.
 */
export function writeAddress(
  { instrument: { symbol, market }, timeframe }: ChartTarget,
  historyChange: "push" | "replace",
): void {
  const oldText = currentAddressText();
  if (oldText === null) {
    return;
  }

  const newText = `?${new URLSearchParams({ coin: symbol, market, timeframe })}`;
  saveLastAddress(newText);
  if (oldText === newText) {
    return;
  }

  if (historyChange === "push") {
    window.history.pushState(null, "", newText);
  } else {
    window.history.replaceState(null, "", newText);
  }
  for (const listener of addressListeners) {
    listener();
  }
}

export function loadLastAddress(): ChartAddress | null {
  try {
    const lastAddressText = localStorage.getItem(LAST_ADDRESS_KEY);
    return lastAddressText
      ? readAddress(new URLSearchParams(lastAddressText))
      : null;
  } catch {
    return null;
  }
}

function saveLastAddress(text: string): void {
  try {
    localStorage.setItem(LAST_ADDRESS_KEY, text);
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
