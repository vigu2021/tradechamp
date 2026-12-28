import {
  act,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { useSyncExternalStore } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listCandles, listInstruments } from "@/features/market-data/api";
import { ChartScreen } from "@/features/market-data/components/chart-screen";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/market-data/timeframes";
import type { Instrument } from "@/features/market-data/types";
import { API_UNAVAILABLE_MESSAGE } from "@/lib/api/error-messages";
import {
  candle,
  instrument,
  openTimes,
} from "@/tests/features/market-data/builders";
import { apiError } from "@/tests/support/api-error";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/market-data/api");
vi.mock("@/features/market-data/chart/chart-canvas", async () => {
  const { FakeCanvas } = await import(
    "@/tests/features/market-data/fake-canvas"
  );
  return {
    MAX_CANDLE_WIDTH: 60,
    ChartCanvas: class extends FakeCanvas {
      constructor(
        _container: HTMLElement,
        events: ConstructorParameters<typeof FakeCanvas>[0],
      ) {
        super(events);
      }
    },
  };
});
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(useAddress()),
}));

const NOW = Date.parse("2026-12-28T06:18:30Z");
const HOUR = 60 * MINUTE_MS;
const REFRESH_MS = 5000;
const btc = instrument();
const eth = instrument({ id: 2, symbol: "ETHUSDT", lastPrice: "2500.1" });
const btcPerp = instrument({ id: 3, market: "perp" });

beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
  vi.stubEnv("TZ", "UTC");
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close() {
    this.open = false;
  };
  vi.mocked(listInstruments).mockImplementation(async () => [
    btc,
    eth,
    btcPerp,
  ]);
  candlesAreSaved();
});

afterEach(() => {
  // First, or the page would answer to the changes below.
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  localStorage.clear();
  goToAddress("/");
});

describe("what it says", () => {
  it("without coins", async () => {
    await openPage("/chart", []);

    expect(screen.getByText("No coins yet.")).toBeTruthy();
  });

  it("about a coin we don't have, with the list to choose another", async () => {
    await openPage("/chart?coin=NOPE&market=spot");
    expect(screen.getByText("We don't have this coin.")).toBeTruthy();

    await click("ETH/USDT");

    expect(screen.getByRole("heading", { name: /ETH\/USDT/ })).toBeTruthy();
    expect(window.location.search).toContain("coin=ETHUSDT");
  });

  it("about a coin without candles", async () => {
    const newCoin = { ...btc, history: null, lastPrice: null };
    await openPage("/chart", [newCoin]);

    expect(screen.getByText("No candles yet for BTC/USDT.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Go to a date" })).toBeNull();
  });

  it("when the API can't be reached, until it can", async () => {
    vi.mocked(listInstruments).mockRejectedValueOnce(
      apiError(500, "internal_error"),
    );
    await openPage("/chart");
    expect(screen.getByRole("alert").textContent).toContain("req-1");

    await click("Try again");

    expect(screen.getByRole("heading", { name: /BTC\/USDT/ })).toBeTruthy();
  });

  it("when the candles can't be loaded, until they can", async () => {
    vi.mocked(listCandles).mockRejectedValue(
      apiError(503, "service_unavailable"),
    );
    await openPage("/chart");
    await wait(10_000);
    expect(screen.getByRole("alert").textContent).toBe(API_UNAVAILABLE_MESSAGE);

    candlesAreSaved();
    await click("Try again");

    expect(screen.queryByRole("alert")).toBeNull();
    expect(readValues()).toContain("close 101.50");
  });

  it("when older candles can't be loaded", async () => {
    candlesAreSaved({ failBefore: NOW - 400 * HOUR });
    await openPage("/chart");
    expect(screen.getByText("Couldn't load more candles.")).toBeTruthy();

    candlesAreSaved();
    await click("Try again");

    expect(screen.queryByText("Couldn't load more candles.")).toBeNull();
  });

  it("when updates fail, and when they work again", async () => {
    await openPage("/chart");
    vi.mocked(listInstruments).mockRejectedValueOnce(
      apiError(500, "internal_error"),
    );
    await wait(REFRESH_MS);
    expect(screen.getByText("Not updating.")).toBeTruthy();

    await wait(REFRESH_MS);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });

  it.each([
    [5, null],
    [7, "Last candle 6 minutes ago"],
    [60 + 2, "Last candle 1 hour ago"],
    [3 * 24 * 60, "Last candle 2 days ago"],
  ])("when the newest candle opened %i minutes ago", async (minutes, text) => {
    const lateCoin = coinSavedUntil(NOW - minutes * MINUTE_MS);
    await openPage("/chart", [lateCoin]);

    expect(screen.queryByText(/^Last candle/)?.textContent ?? null).toBe(text);
  });

  it("at the start of the history", async () => {
    await openPage("/chart");

    await press("Home");

    expect(screen.getByText("History starts Sat 1 Jan 2022")).toBeTruthy();
  });

  it("when the coin on screen is removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=spot");
    vi.mocked(listInstruments).mockImplementation(async () => [eth]);

    await wait(REFRESH_MS);

    expect(screen.getByText("This coin is no longer updated.")).toBeTruthy();
    expect(readValues()).toContain("close 101.50");
  });
});

describe("using it", () => {
  it("shows the coin's price on the page and in the browser tab", async () => {
    await openPage("/chart");

    expect(screen.getByText("48,345.26")).toBeTruthy();
    expect(screen.getByText("-3.31%")).toBeTruthy();
    expect(document.title).toBe("48,345.26 BTC/USDT");
  });

  it("switches timeframe with the buttons and the keys 1 to 6", async () => {
    await openPage("/chart");

    await press("6");
    expect(window.location.search).toContain("timeframe=1d");

    fireEvent.click(screen.getAllByRole("button", { name: "15m" })[0] as Node);
    await wait(0);
    expect(window.location.search).toContain("timeframe=15m");
  });

  it("finds a coin by its name", async () => {
    await openPage("/chart");
    await press("/");
    const list = within(screen.getByRole("dialog"));

    fireEvent.change(list.getByRole("searchbox"), {
      target: { value: "eth/usdt" },
    });
    expect(list.queryByText("BTC/USDT")).toBeNull();
    fireEvent.submit(list.getByRole("searchbox"));
    await wait(0);

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("heading", { name: /ETH\/USDT/ })).toBeTruthy();
  });

  it("shows the notice and link TradingView's licence asks for", async () => {
    await openPage("/chart");
    await press("/");

    const list = within(screen.getByRole("dialog"));

    expect(list.getByText(/Copyright \(c\) 2025 TradingView/)).toBeTruthy();
    expect(list.getByRole("link").getAttribute("href")).toBe(
      "https://www.tradingview.com/",
    );
  });

  it("lists futures apart from spot", async () => {
    await openPage("/chart");
    await press("/");

    await click("Futures");
    await click("BTC/USDT", screen.getByRole("dialog"));

    expect(window.location.search).toContain("market=perp");
  });

  it("goes to a date, starting from the one at the left edge", async () => {
    await openPage("/chart?coin=BTCUSDT&market=spot&from=2025-03-01T00:00Z");
    await click("Go to a date");
    const from = screen.getByLabelText<HTMLInputElement>("From");
    expect(from.value).toBe("2025-03-01");

    fireEvent.change(from, { target: { value: "2024-08-05" } });
    fireEvent.change(screen.getByLabelText("To (optional)"), {
      target: { value: "2026-08-05" },
    });
    await click("Go");

    expect(window.location.search).toContain(
      "timeframe=1d&from=2024-08-05T00:00Z",
    );
    await click("Latest →");
    expect(window.location.search).not.toContain("from=");
  });

  it("leaves the keys alone while a dialog is open", async () => {
    await openPage("/chart");
    await press("/");

    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "6" });

    expect(window.location.search).toContain("timeframe=1h");
  });

  it("tries again on its own when loading new candles failed", async () => {
    await openPage("/chart");
    const grownCoin = coinSavedUntil(NOW + MINUTE_MS);
    vi.mocked(listInstruments).mockImplementation(async () => [
      { ...grownCoin },
    ]);
    vi.mocked(listCandles).mockRejectedValue(apiError(500, "internal_error"));
    await wait(REFRESH_MS);
    expect(screen.getByText("Not updating.")).toBeTruthy();

    candlesAreSaved();
    await wait(REFRESH_MS);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });
});

async function openPage(
  address: string,
  instruments?: Instrument[],
): Promise<void> {
  if (instruments) {
    vi.mocked(listInstruments).mockImplementation(async () => instruments);
  }
  goToAddress(address);
  renderWithQueryClient(<ChartScreen />);
  await wait(0);
}

async function wait(milliseconds: number): Promise<void> {
  await act(() => vi.advanceTimersByTimeAsync(milliseconds + 20));
}

async function click(name: string, inside = document.body): Promise<void> {
  fireEvent.click(within(inside).getByRole("button", { name }));
  await wait(0);
}

async function press(key: string): Promise<void> {
  fireEvent.keyDown(document.body, { key });
  await wait(0);
}

/** The candle a screen reader reads. */
function readValues(): string {
  return screen.getByRole("slider").getAttribute("aria-valuetext") ?? "";
}

function coinSavedUntil(newestOpenTime: number): Instrument {
  const oldestOpenTime = btc.history?.oldestOpenTime ?? 0;
  return { ...btc, history: { oldestOpenTime, newestOpenTime } };
}

function candlesAreSaved({ failBefore = 0 } = {}): void {
  vi.mocked(listCandles).mockImplementation(
    async ({ timeframe, until, count }) => {
      if (until < failBefore) {
        throw apiError(500, "internal_error");
      }
      const start = Math.max(
        until - count * TIMEFRAME_RULES[timeframe].lengthMs,
        btc.history?.oldestOpenTime ?? 0,
      );
      return openTimes(timeframe, start, Math.min(until, NOW)).map((time) =>
        candle(time),
      );
    },
  );
}

/** Next.js makes `useSearchParams` follow `window.history`. So does this. */
function useAddress(): string {
  return useSyncExternalStore(
    (onChange) => {
      const { pushState, replaceState } = window.history;
      window.history.pushState = (...step) => {
        pushState.apply(window.history, step);
        onChange();
      };
      window.history.replaceState = (...step) => {
        replaceState.apply(window.history, step);
        onChange();
      };
      return () => Object.assign(window.history, { pushState, replaceState });
    },
    () => window.location.search,
  );
}

function goToAddress(address: string): void {
  window.history.replaceState(null, "", address);
}
