import {
  act,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { useSyncExternalStore } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listCandles, listInstruments } from "@/features/chart/api";
import { ChartScreen } from "@/features/chart/components/chart-screen";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Instrument } from "@/features/chart/types";
import { API_UNAVAILABLE_MESSAGE } from "@/lib/api/error-messages";
import { candle, openTimes } from "@/tests/features/chart/builders";
import {
  candlesAnswer,
  FakeBinance,
} from "@/tests/features/chart/fake-binance";
import { apiError } from "@/tests/support/api-error";
import { instrument } from "@/tests/support/coins";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/chart/api");
vi.mock("@/features/chart/engine/canvas/chart-canvas", async () => {
  const { FakeCanvas } = await import("@/tests/features/chart/fake-canvas");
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
const REFRESH_MS = 60_000;
const REST_MS = 200;
const btc = instrument();
const eth = instrument({
  id: 2,
  symbol: "ETHUSDT",
  baseAsset: "ETH",
  lastPrice: "2500.1",
});

/** Next.js can take a while to report a changed address. */
let addressDelayMs: number;
let reportedAddress: string;
let binance: FakeBinance;

beforeEach(() => {
  addressDelayMs = 0;
  vi.useFakeTimers({ now: NOW });
  vi.stubEnv("TZ", "UTC");
  binance = new FakeBinance();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close() {
    this.open = false;
  };
  vi.mocked(listInstruments).mockImplementation(async () => [btc, eth]);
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
    await openPage("/chart?coin=NOPE&market=perp");
    expect(screen.getByText("We don't have this coin.")).toBeTruthy();

    await click("ETH/USDT Futures");

    expect(screen.getByRole("heading", { name: /ETH\/USDT/ })).toBeTruthy();
    expect(window.location.search).toContain("coin=ETHUSDT");
  });

  it("about a coin we don't have, and keeps the timeframe for the next one", async () => {
    await openPage("/chart?coin=NOPE&market=perp&timeframe=1d");

    await click("ETH/USDT Futures");

    expect(window.location.search).toContain("timeframe=1d");
  });

  it("about a coin without candles", async () => {
    const newCoin = { ...btc, history: null, lastPrice: null };
    await openPage("/chart", [newCoin]);

    expect(screen.getByText("No candles yet for BTC/USDT.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Go to a date" })).toBeNull();
  });

  it("nothing of the last coin about one without candles, until it has some", async () => {
    const newCoin = { ...eth, history: null, lastPrice: null };
    await openPage("/chart", [btc, newCoin]);
    await press("/");
    await click("ETH/USDT Futures", screen.getByRole("dialog"));
    expect(document.title).toBe("ETH/USDT");
    expect(readValues()).toBe("No candles");

    vi.mocked(listInstruments).mockImplementation(async () => [btc, eth]);
    await wait(REFRESH_MS);

    expect(document.title).toBe("2,500.1 ETH/USDT");
    expect(readValues()).toContain("close 101.5");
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

  it("keeps saying it, with the same Try again, while the API stays down", async () => {
    vi.mocked(listInstruments).mockRejectedValue(
      apiError(503, "service_unavailable"),
    );
    await openPage("/chart");
    await wait(4000);
    const tryAgain = screen.getByRole("button", { name: "Try again" });

    for (let i = 0; i < 14; i++) {
      await wait(5000);
      expect(screen.getByRole("button", { name: "Try again" })).toBe(tryAgain);
    }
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

  it("at the start of the history", async () => {
    await openPage("/chart");

    await press("Home");

    expect(screen.getByText("History starts Sat 1 Jan 2022")).toBeTruthy();
  });

  it("when the coin on screen is removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    vi.mocked(listInstruments).mockImplementation(async () => [eth]);

    await wait(REFRESH_MS);

    expect(screen.getByText("This coin is no longer updated.")).toBeTruthy();
    expect(readValues()).toContain("close 101.50");
  });

  it("when candles are asked for of a coin that was removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    vi.mocked(listInstruments).mockImplementation(async () => [eth]);
    vi.mocked(listCandles).mockRejectedValue(
      apiError(404, "instrument_not_found"),
    );
    await wait(REFRESH_MS);

    await press("6");

    expect(screen.getByText("We no longer have this coin.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("when older candles are asked for of a coin that was removed", async () => {
    candlesAreSaved({ failBefore: NOW - 400 * HOUR });
    await openPage("/chart?coin=BTCUSDT&market=perp");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();

    vi.mocked(listInstruments).mockImplementation(async () => [eth]);
    await wait(REFRESH_MS);

    expect(screen.getByText("Couldn't load more candles.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("when a coin is removed before it has candles", async () => {
    await openPage("/chart", [{ ...btc, history: null, lastPrice: null }]);
    vi.mocked(listInstruments).mockImplementation(async () => [eth]);

    await wait(REFRESH_MS);

    expect(screen.getByText("We no longer have this coin.")).toBeTruthy();
    expect(screen.queryByText(/No candles yet/)).toBeNull();
  });
});

describe("the live price", () => {
  const NEWEST_HOUR = NOW - (NOW % HOUR);

  beforeEach(() => {
    binance.isUp = true;
    binance.answerCandles = async () =>
      candlesAnswer([candle(NEWEST_HOUR, "49000")]);
  });

  it("moves on the page, in the readout and in the browser tab", async () => {
    await openPage("/chart");

    await tick("50500.5");

    const price = priceOnTop("50,500.50");
    expect(price.className).not.toContain("text-soft");
    expect(screen.getByText("+1.00%")).toBeTruthy();
    expect(document.title).toBe("50,500.50 BTC/USDT");
    expect(readValues()).toContain("close 50,500.50");
    expect(screen.queryByText(/Not live/)).toBeNull();
  });

  it("goes grey with a note when the connection is lost, until it is back", async () => {
    await openPage("/chart");
    await tick("50500.5");
    binance.isUp = false;

    act(() => binance.socket.drop());
    expect(priceOnTop("50,500.50").className).toContain("text-soft");
    expect(screen.getByText("Not live. Reconnecting...")).toBeTruthy();
    binance.isUp = true;
    await wait(11_000);
    await tick("50600", 3);

    expect(priceOnTop("50,600.00").className).not.toContain("text-soft");
    expect(screen.queryByText(/Not live/)).toBeNull();
  });

  it("falls back to our server's once that is newer", async () => {
    await openPage("/chart");
    await tick("50500.5");
    binance.isUp = false;
    act(() => binance.socket.drop());
    const newerCoin = {
      ...coinSavedUntil(NOW + MINUTE_MS),
      lastPrice: "50700.25",
    };
    vi.mocked(listInstruments).mockImplementation(async () => [newerCoin]);

    await wait(REFRESH_MS);

    expect(priceOnTop("50,700.25").className).toContain("text-soft");
  });

  it("falls back to our server's once that corrected the candle", async () => {
    const minute = NOW - MINUTE_MS - 30_000;
    binance.answerCandles = async () =>
      candlesAnswer([candle(minute - MINUTE_MS, "208")]);
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1m", [
      coinSavedUntil(minute - MINUTE_MS),
    ]);
    act(() =>
      // Binance's last message of a candle comes a little after its end.
      binance.socket.sendCandle(candle(minute, "209"), 5, minute + 60_300),
    );
    await wait(0);
    expect(priceOnTop("209.00")).toBeTruthy();
    binance.isUp = false;
    act(() => binance.socket.drop());
    const corrected = { ...coinSavedUntil(minute), lastPrice: "101.5" };
    vi.mocked(listInstruments).mockImplementation(async () => [corrected]);

    await wait(REFRESH_MS);

    expect(priceOnTop("101.50")).toBeTruthy();
  });

  it("is the slider's end, also while reading an older candle", async () => {
    await openPage("/chart");
    act(() =>
      binance.socket.sendCandle(candle(NEWEST_HOUR + HOUR, "50600"), 1),
    );
    await wait(0);

    await press("ArrowLeft");

    const slider = screen.getByRole("slider");
    expect(slider.getAttribute("aria-valuemax")).toBe(
      String(NEWEST_HOUR + HOUR),
    );
    expect(slider.getAttribute("aria-valuenow")).toBe(String(NEWEST_HOUR));
  });

  it("never stands next to another coin's name", async () => {
    await openPage("/chart");
    await tick("50500.5");
    const setTitle = vi.spyOn(document, "title", "set");

    // As with Back, the page knows of the other coin before the chart does.
    act(() => goToAddress("/chart?coin=ETHUSDT&market=perp&timeframe=1h"));
    await wait(0);

    expect(setTitle).toHaveBeenCalled();
    expect(setTitle).not.toHaveBeenCalledWith(
      expect.stringMatching(/^50,500.*ETH/),
    );
  });

  it("says nothing of our server failing while Binance goes on", async () => {
    await openPage("/chart");
    vi.mocked(listInstruments).mockRejectedValue(
      apiError(500, "internal_error"),
    );

    await wait(REFRESH_MS + 10_000);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });

  it("isn't live for a coin that stopped trading", async () => {
    await openPage("/chart", [{ ...btc, isTrading: false }]);

    expect(screen.getByText("Not trading on Binance.")).toBeTruthy();
    expect(priceOnTop("48,345.26").className).toContain("text-soft");
    expect(binance.sockets).toHaveLength(0);
  });

  it("stops for a coin that is removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    vi.mocked(listInstruments).mockImplementation(async () => [eth]);

    await wait(REFRESH_MS);

    expect(binance.openSockets).toHaveLength(0);
    expect(screen.getByText("This coin is no longer updated.")).toBeTruthy();
  });

  it("has no 24h change when our newest candle is over an hour old", async () => {
    const savedMinute = NEWEST_HOUR - 50 * MINUTE_MS;
    binance.answerCandles = async () =>
      candlesAnswer([
        candle(NEWEST_HOUR - HOUR, "50400"),
        candle(NEWEST_HOUR, "50500.5"),
      ]);

    // Also before the first message, when only the candle's opening time is known.
    await openPage("/chart", [coinSavedUntil(savedMinute)]);
    expect(priceOnTop("50,500.50")).toBeTruthy();
    expect(screen.queryByText("24h")).toBeNull();
  });

  it("has none for an old saved price either", async () => {
    binance.isUp = false;

    await openPage("/chart", [coinSavedUntil(NEWEST_HOUR - 50 * MINUTE_MS)]);

    expect(priceOnTop("48,345.26")).toBeTruthy();
    expect(screen.queryByText("24h")).toBeNull();
  });

  async function tick(close: string, tradeCount = 2): Promise<void> {
    act(() =>
      binance.socket.sendCandle(candle(NEWEST_HOUR, close), tradeCount),
    );
    await wait(0);
  }

  function priceOnTop(price: string): HTMLElement {
    return within(screen.getByRole("banner")).getByText(price);
  }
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

  it("goes to a date, starting from the one at the left edge", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-01T00:00Z");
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
    await press("End");
    expect(window.location.search).not.toContain("from=");
  });

  it("starts Go to at the left edge at the newest candles too", async () => {
    await openPage("/chart");
    await click("Go to a date");

    const from = screen.getByLabelText<HTMLInputElement>("From");

    // 100 candles of an hour back.
    expect(from.value).toBe("2026-12-24");
    expect(from.required).toBe(true);
    expect(from.min).toBe("2022-01-01");
  });

  it("starts Go to at a day it accepts, also when the first candle opens a day earlier", async () => {
    vi.stubEnv("TZ", "Asia/Bangkok");
    await openYoungCoin("2026-08-05T17:30Z");

    await click("Go to a date");

    const from = screen.getByLabelText<HTMLInputElement>("From");
    expect(from.min).toBe("2026-08-06");
    expect(from.value).toBe("2026-08-06");
  });

  it("reads a candle within the range of the slider", async () => {
    await openYoungCoin("2026-08-05T17:30Z");
    for (let i = 0; i < 101; i++) {
      await press("ArrowLeft");
    }

    const slider = screen.getByRole("slider");
    const firstCandle = String(Date.parse("2026-08-05T16:00Z"));
    expect(slider.getAttribute("aria-valuenow")).toBe(firstCandle);
    expect(slider.getAttribute("aria-valuemin")).toBe(firstCandle);
  });

  it("writes the place in the address once the chart stands still", async () => {
    await openPage("/chart");
    await press("PageUp");
    expect(window.location.search).not.toContain("from=");

    await wait(REST_MS);

    expect(window.location.search).toMatch(/from=2026-12-2\dT\d\d:00Z/);
  });

  it("keeps the place it has moved to when switching before it stands still", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-10T00:00Z");
    await press("PageUp");

    await press("5");

    expect(window.location.search).toContain(
      "timeframe=4h&from=2025-03-05T20:00Z",
    );
  });

  it("doesn't leave an old date in the address", async () => {
    await openPage("/chart");
    await goTo("2024-08-05");
    expect(window.location.search).toContain("from=2024-08-05T00:00Z");

    await press("End");
    await wait(REST_MS);

    expect(window.location.search).not.toContain("from=");
  });

  it("isn't pulled back when Next.js reports an old address late", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-10T00:00Z");
    addressDelayMs = 100;
    await press("PageUp");
    await wait(REST_MS);
    await press("PageUp");

    await wait(3 * REST_MS);

    // Two screens of 100 hours back, not one.
    expect(window.location.search).toContain("from=2025-03-01T16:00Z");
  });

  it("makes a step for Back of a coin or a date, not of a timeframe", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    const stepsBefore = window.history.length;

    await press("6");
    expect(window.history.length).toBe(stepsBefore);

    await goTo("2024-08-05");
    expect(window.history.length).toBe(stepsBefore + 1);

    await press("End");
    expect(window.history.length).toBe(stepsBefore + 1);

    await press("/");
    await click("ETH/USDT Futures", screen.getByRole("dialog"));
    expect(window.history.length).toBe(stepsBefore + 2);
  });

  it("goes back to the date before", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-10T00:00Z");
    const values = readValues();
    await goTo("2024-08-05");
    expect(readValues()).not.toBe(values);

    goToAddress(
      "/chart?coin=BTCUSDT&market=perp&timeframe=1h&from=2025-03-10T00:00Z",
    );
    await wait(0);

    expect(readValues()).toBe(values);
  });

  it("shows nothing of the last coin after Back and Forward to one without candles", async () => {
    const newCoin = instrument({
      id: 4,
      symbol: "NEWUSDT",
      baseAsset: "NEW",
      history: null,
    });
    await openPage("/chart?coin=BTCUSDT&market=perp", [btc, newCoin]);
    await press("/");
    await click("NEW/USDT Futures", screen.getByRole("dialog"));
    const newCoinAddress = window.location.search;
    goToAddress("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    await wait(REST_MS);
    expect(readValues()).toContain("close");

    goToAddress(newCoinAddress);
    await wait(REST_MS);
    await press("Home");
    await wait(REST_MS);

    expect(readValues()).toBe("No candles");
    expect(window.location.search).toBe(newCoinAddress);
  });

  it("doesn't write over the address Back has just gone to", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-10T00:00Z");
    await press("PageUp");
    addressDelayMs = 300;

    goToAddress("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    await wait(4 * REST_MS);

    expect(window.location.search).not.toContain("from=");
    expect(readValues()).toContain("28 Dec 2026");
  });

  it("resets the chart from the right-click menu", async () => {
    await openPage("/chart?from=2025-03-01T16:00Z");

    const isBrowserMenuShown = fireEvent.contextMenu(
      screen.getByRole("slider"),
    );
    await click("Reset chart");

    expect(isBrowserMenuShown).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(window.location.search).not.toContain("from=");
    expect(readValues()).toContain("28 Dec 2026");
  });

  it("resets the chart with Alt+R, whatever letter that types", async () => {
    await openPage("/chart?from=2025-03-01T16:00Z");

    fireEvent.keyDown(document.body, { key: "®", code: "KeyR", altKey: true });
    await wait(0);

    expect(window.location.search).not.toContain("from=");
  });

  it("resets the chart with Alt+R right after a click on a button", async () => {
    await openPage("/chart?from=2025-03-01T16:00Z");

    fireEvent.keyDown(
      screen.getAllByRole("button", { name: "4h" })[0] ?? document.body,
      { code: "KeyR", altKey: true },
    );
    await wait(0);

    expect(window.location.search).not.toContain("from=");
  });

  it("closes the right-click menu with a click beside it", async () => {
    await openPage("/chart");
    fireEvent.contextMenu(screen.getByRole("slider"));

    fireEvent.click(screen.getByRole("dialog"));

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens no menu on a long press, which reads a candle", async () => {
    await openPage("/chart");

    const isBrowserMenuShown = fireEvent(
      screen.getByRole("slider"),
      new PointerEvent("contextmenu", {
        bubbles: true,
        cancelable: true,
        pointerType: "touch",
      }),
    );

    expect(isBrowserMenuShown).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("goes back to the newest candle with a button that is only there when needed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    expect(screen.queryByRole("button", { name: "Newest candle" })).toBeNull();
    await goTo("2024-08-05");

    await click("Newest candle");

    expect(window.location.search).not.toContain("from=");
    expect(readValues()).toContain("28 Dec 2026");
    expect(screen.queryByRole("button", { name: "Newest candle" })).toBeNull();
  });

  it("resets the zoom too", async () => {
    await openPage("/chart");
    await press("PageUp");
    await wait(REST_MS);
    const oneScreenBack = window.location.search;
    await press("+");
    await press("+");

    await pressReset();
    await press("PageUp");
    await wait(REST_MS);

    expect(oneScreenBack).toContain("from=");
    expect(window.location.search).toBe(oneScreenBack);
  });

  describe("while Next.js still reports the address before", () => {
    const btcAddress = "/chart?coin=BTCUSDT&market=perp&timeframe=1h";

    beforeEach(async () => {
      await openPage(btcAddress);
      addressDelayMs = 200;
    });

    it("goes Back from a coin", async () => {
      await chooseEth();

      goToAddress(btcAddress);
      await wait(3 * addressDelayMs);

      expect(window.location.search).toContain("coin=BTCUSDT");
      expect(screen.getByRole("heading", { name: /BTC/ })).toBeTruthy();
      expect(screen.getByRole("slider").ariaLabel).toContain("BTC");
    });

    it("resets the timeframe just chosen", async () => {
      await press("6");
      await pressReset();
      await wait(3 * addressDelayMs);

      expect(window.location.search).toContain("timeframe=1d");
    });

    it("goes to the newest candle of the coin just chosen", async () => {
      await goTo("2024-08-05");
      await chooseEth();

      await click("Newest candle");
      await wait(3 * addressDelayMs);

      expect(window.location.search).toBe(
        "?coin=ETHUSDT&market=perp&timeframe=1h",
      );
    });
  });

  it("goes on writing the address after a link that says the same in another order", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    goToAddress("/chart?timeframe=1h&market=perp&coin=BTCUSDT");
    await wait(REST_MS);

    await press("PageUp");
    await wait(REST_MS);

    expect(window.location.search).toContain("from=");
  });

  it("leaves the browser's own shortcuts alone", async () => {
    await openPage("/chart");

    fireEvent.keyDown(document.body, { key: "6", ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "6", metaKey: true });

    expect(window.location.search).toContain("timeframe=1h");
  });

  it("leaves the keys alone while a dialog is open", async () => {
    await openPage("/chart");
    await press("/");

    fireEvent.keyDown(screen.getByRole("searchbox"), { key: "6" });

    expect(window.location.search).toContain("timeframe=1h");
  });

  it("leaves Alt+R alone while a dialog is open", async () => {
    await openPage("/chart?from=2025-03-01T16:00Z");
    await press("/");

    await pressReset();

    expect(window.location.search).toContain("from=2025-03-01T16:00Z");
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
  reportedAddress = window.location.search;
  renderWithQueryClient(<ChartScreen />);
  await wait(0);
}

/** On 4h, at the first candle. */
async function openYoungCoin(firstMinute: string): Promise<void> {
  const oldestOpenTime = Date.parse(firstMinute);
  const youngCoin = instrument({
    history: { oldestOpenTime, newestOpenTime: NOW },
  });
  candlesAreSaved({ oldestOpenTime: Date.parse("2026-08-05T16:00Z") });
  await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=4h", [youngCoin]);
  await press("Home");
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

async function pressReset(): Promise<void> {
  fireEvent.keyDown(document.body, { code: "KeyR", altKey: true });
  await wait(0);
}

async function chooseEth(): Promise<void> {
  await press("/");
  await click("ETH/USDT Futures", screen.getByRole("dialog"));
}

async function goTo(day: string): Promise<void> {
  await click("Go to a date");
  fireEvent.change(screen.getByLabelText("From"), { target: { value: day } });
  await click("Go");
}

/** The candle a screen reader reads. */
function readValues(): string {
  return screen.getByRole("slider").getAttribute("aria-valuetext") ?? "";
}

function coinSavedUntil(newestOpenTime: number): Instrument {
  const oldestOpenTime = btc.history?.oldestOpenTime ?? 0;
  return { ...btc, history: { oldestOpenTime, newestOpenTime } };
}

function candlesAreSaved({
  failBefore = 0,
  oldestOpenTime = btc.history?.oldestOpenTime ?? 0,
} = {}): void {
  vi.mocked(listCandles).mockImplementation(
    async ({ timeframe, until, count }) => {
      if (until < failBefore) {
        throw apiError(500, "internal_error");
      }
      const start = Math.max(
        until - count * TIMEFRAME_RULES[timeframe].lengthMs,
        oldestOpenTime,
      );
      return openTimes(timeframe, start, Math.min(until, NOW)).map((time) =>
        candle(time),
      );
    },
  );
}

/** Next.js makes `useSearchParams` follow `window.history`. So does this. */
function useAddress(): string {
  return useSyncExternalStore(followAddress, () => reportedAddress);
}

function followAddress(onChange: () => void): () => void {
  const { pushState, replaceState } = window.history;
  const report = () => {
    const address = window.location.search;
    const tell = () => {
      reportedAddress = address;
      onChange();
    };
    if (addressDelayMs === 0) {
      tell();
    } else {
      setTimeout(tell, addressDelayMs);
    }
  };
  window.history.pushState = (...step) => {
    pushState.apply(window.history, step);
    report();
  };
  window.history.replaceState = (...step) => {
    replaceState.apply(window.history, step);
    report();
  };
  return () => Object.assign(window.history, { pushState, replaceState });
}

/** What Back, Forward and a new address do: the browser goes there and says so at once. */
function goToAddress(address: string): void {
  window.history.replaceState(null, "", address);
  window.dispatchEvent(new PopStateEvent("popstate"));
}
