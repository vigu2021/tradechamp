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
import type { VisibleRange } from "@/features/chart/engine/canvas/chart-canvas";
import { MOUSE_MOVES, SHORTCUTS } from "@/features/chart/shortcuts";
import {
  MINUTE_MS,
  TIMEFRAME_RULES,
  TIMEFRAMES,
} from "@/features/chart/timeframes";
import type { Candle, Instrument } from "@/features/chart/types";
import { API_UNAVAILABLE_MESSAGE } from "@/lib/api/error-messages";
import type { Timeframe } from "@/lib/api/generated";
import {
  candle,
  lastMinutes,
  openTimes,
} from "@/tests/features/chart/builders";
import { FakeBackend } from "@/tests/features/chart/fake-backend";
import type { FakeCanvas } from "@/tests/features/chart/fake-canvas";
import { apiError } from "@/tests/support/api-error";
import { instrument } from "@/tests/support/coins";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

/** The pretend canvas of the chart on the page. */
const opened = vi.hoisted((): { canvas: FakeCanvas | null } => ({
  canvas: null,
}));

vi.mock("@/features/chart/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/features/chart/api")>()),
  listCandles: vi.fn(),
  listInstruments: vi.fn(),
}));
vi.mock("@/features/chart/engine/canvas/chart-canvas", async () => {
  const { FakeCanvas } = await import("@/tests/features/chart/fake-canvas");
  return {
    ChartCanvas: class extends FakeCanvas {
      constructor(
        _container: HTMLElement,
        events: ConstructorParameters<typeof FakeCanvas>[0],
      ) {
        super(events);
        opened.canvas = this;
      }
    },
  };
});
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(useAddress()),
}));

const NOW = Date.parse("2026-12-28T06:18:30Z");
const HOUR = 60 * MINUTE_MS;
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
let backend: FakeBackend;

beforeEach(() => {
  addressDelayMs = 0;
  vi.useFakeTimers({ now: NOW });
  vi.stubEnv("TZ", "UTC");
  backend = new FakeBackend();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close() {
    this.open = false;
  };
  coinsAre([btc, eth]);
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

  it("without a price in the tab once the last coin is removed", async () => {
    await openPage("/chart", [btc]);
    await sendCoins([]);

    expect(screen.getByText("No coins yet.")).toBeTruthy();
    expect(document.title).toBe("Chart | Tradechamp");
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

  it("about a coin we don't have, and opens the next one on the last timeframe", async () => {
    localStorage.setItem("tradechamp.last-chart", "?coin=BTCUSDT&timeframe=4h");
    await openPage("/chart?coin=NOPE&market=perp");

    await click("ETH/USDT Futures");

    expect(window.location.search).toContain("timeframe=4h");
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
    await openPicker();
    await click("ETH/USDT Futures", screen.getByRole("dialog"));
    expect(document.title).toBe("ETH/USDT");
    expect(readValues()).toBe("No candles");

    await sendCoins([btc, eth]);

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

  it("when the candles can't be loaded, and waits for Try again", async () => {
    vi.mocked(listCandles).mockRejectedValue(apiError(500, "internal_error"));
    await openPage("/chart");
    expect(screen.getByRole("alert")).toBeTruthy();
    vi.mocked(listCandles).mockClear();

    await sendCoins([coinSavedUntil(NOW)]);
    expect(listCandles).not.toHaveBeenCalled();

    candlesAreSaved();
    await click("Try again");
    expect(readValues()).toContain("28 Dec 2026");
  });

  it("when a date can't be loaded, until Go to asks for it again", async () => {
    await openPage("/chart");
    vi.mocked(listCandles).mockRejectedValue(apiError(500, "internal_error"));
    await goTo("2024-08-05");
    expect(screen.getByRole("alert")).toBeTruthy();

    candlesAreSaved();
    await goTo("2024-08-05");

    expect(screen.queryByRole("alert")).toBeNull();
    expect(leftEdge()).toBe("2024-08-05T00:00");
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
    vi.mocked(listInstruments).mockRejectedValue(
      apiError(500, "internal_error"),
    );
    backend.isUp = false;
    act(() => backend.socket.drop());
    await wait(1000);
    act(() => backend.socket.drop());
    await wait(0);
    expect(screen.getByText("Not updating.")).toBeTruthy();

    backend.isUp = true;
    await wait(2000);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });

  it("at the start of the history", async () => {
    await openPage("/chart");
    await goTo("2022-01-01");

    expect(screen.getByText("History starts Sat 1 Jan 2022")).toBeTruthy();
  });

  it("when the coin on screen is removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    await sendCoins([eth]);

    expect(screen.getByText("We don't have this coin.")).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(document.title).toBe("Chart | Tradechamp");
  });
});

describe("the coin list", () => {
  it("is asked for once, also when the window gets the focus, and then comes by websocket", async () => {
    await openPage("/chart");

    for (let minute = 0; minute < 10; minute++) {
      await wait(MINUTE_MS);
      act(() => {
        document.dispatchEvent(
          new Event("visibilitychange", { bubbles: true }),
        );
      });
    }

    expect(listInstruments).toHaveBeenCalledOnce();
    expect(backend.sockets).toHaveLength(1);
  });

  it("comes before the websocket, and prices only after the candles", async () => {
    const coins = Promise.withResolvers<Instrument[]>();
    const candles = Promise.withResolvers<Candle[]>();
    vi.mocked(listInstruments).mockReturnValue(coins.promise);
    vi.mocked(listCandles).mockReturnValue(candles.promise);
    await openPage("/chart");
    expect(backend.sockets).toHaveLength(0);

    coins.resolve([btc]);
    await wait(0);
    expect(backend.sockets).toHaveLength(1);
    expect(listCandles).toHaveBeenCalled();
    expect(backend.followed).toEqual([]);

    candles.resolve(
      openTimes("1h", NOW - 200 * HOUR, NOW).map((t) => candle(t)),
    );
    await wait(0);
    expect(backend.followed).toEqual([btc.id]);
  });

  it("shows the first coin on a page that had none", async () => {
    await openPage("/chart", []);

    await sendCoins([btc]);

    expect(screen.getByRole("heading", { name: /BTC\/USDT/ })).toBeTruthy();
    expect(readValues()).toContain("close 101.5");
    expect(backend.followed).toEqual([btc.id]);
  });

  it("isn't replaced by an older answer that arrives late", async () => {
    await openPage("/chart");
    const slowAnswer = Promise.withResolvers<Instrument[]>();
    vi.mocked(listInstruments).mockReturnValue(slowAnswer.promise);
    await refuseConnections(1);
    await sendCoinsAfterReconnecting([{ ...btc, lastPrice: "50000" }]);
    expect(document.title).toBe("50,000.00 BTC/USDT");

    slowAnswer.resolve([{ ...btc, lastPrice: "40000" }]);
    await wait(0);

    expect(document.title).toBe("50,000.00 BTC/USDT");
  });

  it("is asked for when we are refused, and a slow answer isn't cut off by the next try", async () => {
    await openPage("/chart");
    vi.mocked(listInstruments).mockClear();
    const slowAnswer = Promise.withResolvers<Instrument[]>();
    vi.mocked(listInstruments).mockReturnValue(slowAnswer.promise);

    await refuseConnections(3);
    expect(listInstruments).toHaveBeenCalledOnce();
    slowAnswer.resolve([{ ...btc, lastPrice: "40000" }]);
    await wait(0);

    expect(document.title).toBe("40,000.00 BTC/USDT");
  });

  it("is no longer listened to once the page is closed", async () => {
    await openPage("/chart");

    cleanup();
    await wait(MINUTE_MS);

    expect(backend.openSockets).toEqual([]);
    expect(backend.sockets).toHaveLength(1);
  });

  /** The connection is lost, and then this many tries fail. */
  async function refuseConnections(count: number): Promise<void> {
    backend.isUp = false;
    act(() => backend.socket.drop());
    for (let i = 0; i < count; i++) {
      await wait(1000 * 2 ** i);
      act(() => backend.socket.drop());
    }
    await wait(0);
  }

  async function sendCoinsAfterReconnecting(
    instruments: Instrument[],
  ): Promise<void> {
    backend.coins = instruments;
    backend.isUp = true;
    await wait(2000);
  }
});

describe("the live price", () => {
  const LIVE_MINUTE = NOW - (NOW % MINUTE_MS);

  beforeEach(() => {
    backend.minutes = lastMinutes(LIVE_MINUTE, "49000");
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
    backend.isUp = false;

    act(() => backend.socket.drop());
    expect(priceOnTop("50,500.50").className).toContain("text-soft");
    expect(screen.getByText("Not live. Reconnecting...")).toBeTruthy();
    backend.isUp = true;
    await wait(1000);
    await tick("50600");

    expect(priceOnTop("50,600.00").className).not.toContain("text-soft");
    expect(screen.queryByText(/Not live/)).toBeNull();
  });

  it("falls back to our server's once that is newer", async () => {
    await openPage("/chart");
    await tick("50500.5");
    const newerCoin = {
      ...coinSavedUntil(NOW + MINUTE_MS),
      lastPrice: "50700.25",
    };
    await loseConnection([newerCoin]);

    expect(priceOnTop("50,700.25").className).toContain("text-soft");
  });

  it.each([
    { saved: "a newer minute", savedUntil: NOW + MINUTE_MS },
    { saved: "the same minute", savedUntil: LIVE_MINUTE },
  ])("gives way to $saved once that is saved, and stays live", async ({
    savedUntil,
  }) => {
    await openPage("/chart");
    await tick("50500.5");

    await sendCoins([{ ...coinSavedUntil(savedUntil), lastPrice: "50700.25" }]);

    expect(priceOnTop("50,700.25").className).not.toContain("text-soft");
  });

  it("falls back to our server's once that corrected the candle", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1m");
    await tick("209");
    expect(priceOnTop("209.00")).toBeTruthy();
    const corrected = { ...coinSavedUntil(LIVE_MINUTE), lastPrice: "101.5" };
    await loseConnection([corrected]);

    expect(priceOnTop("101.50")).toBeTruthy();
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

  it("says nothing of candles that can't be loaded while it goes on", async () => {
    await openPage("/chart");
    vi.mocked(listCandles).mockRejectedValue(apiError(500, "internal_error"));

    await sendCoins([coinSavedUntil(LIVE_MINUTE)]);
    await wait(10_000);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });

  it("isn't live for a coin that stopped trading", async () => {
    await openPage("/chart", [{ ...btc, isTrading: false }]);

    expect(screen.getByText("Not trading on Binance.")).toBeTruthy();
    expect(priceOnTop("48,345.26").className).toContain("text-soft");
    expect(backend.followed).toEqual([]);
  });

  it("stops for a coin that is removed", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp");
    expect(backend.followed).toEqual([btc.id]);

    await sendCoins([eth]);

    expect(backend.followed).toEqual([btc.id, null]);
  });

  it("has no 24h change when our newest candle is over an hour old", async () => {
    backend.minutes = lastMinutes(LIVE_MINUTE, "50500.5");

    await openPage("/chart", [coinSavedUntil(LIVE_MINUTE - 68 * MINUTE_MS)]);
    expect(priceOnTop("50,500.50")).toBeTruthy();
    expect(screen.queryByText("24h")).toBeNull();
  });

  it("has none for an old saved price either", async () => {
    backend.minutes = [];

    await openPage("/chart", [coinSavedUntil(LIVE_MINUTE - 68 * MINUTE_MS)]);

    expect(priceOnTop("48,345.26")).toBeTruthy();
    expect(screen.queryByText("24h")).toBeNull();
  });

  async function tick(close: string): Promise<void> {
    const minutes = lastMinutes(LIVE_MINUTE, close);
    act(() => backend.socket.sendMinutes(btc.id, minutes));
    await wait(0);
  }

  /** Our server can't be connected to any more, but still answers with these coins. */
  async function loseConnection(coins: Instrument[]): Promise<void> {
    coinsAre(coins);
    backend.isUp = false;
    act(() => backend.socket.drop());
    await wait(1000);
    act(() => backend.socket.drop());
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

  it("switches timeframe with the buttons", async () => {
    await openPage("/chart");

    await chooseTimeframe("1d");
    expect(window.location.search).toContain("timeframe=1d");

    await chooseTimeframe("15m");
    expect(window.location.search).toContain("timeframe=15m");
  });

  it("finds a coin by its name", async () => {
    await openPage("/chart");
    await openPicker();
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
    await openPicker();

    const list = within(screen.getByRole("dialog"));

    expect(list.getByText(/Copyright \(c\) 2025 TradingView/)).toBeTruthy();
    expect(list.getByRole("link").getAttribute("href")).toBe(
      "https://www.tradingview.com/",
    );
  });

  it("goes to a date, starting from the one at the left edge", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");
    const stepsBefore = window.history.length;
    await click("Go to a date");
    const date = screen.getByLabelText<HTMLInputElement>("Date");
    expect(date.value).toBe("2025-03-01");

    fireEvent.change(date, { target: { value: "2024-08-05" } });
    await click("Go");

    expect(window.location.search).toContain("timeframe=1h");
    expect(leftEdge()).toBe("2024-08-05T00:00");
    expect(window.history.length).toBe(stepsBefore);
  });

  it("goes to the start of the day in the viewer's own time", async () => {
    vi.stubEnv("TZ", "Asia/Bangkok");
    await openPage("/chart");

    await goTo("2024-08-05");

    // 7 hours before midnight UTC.
    expect(leftEdge()).toBe("2024-08-04T17:00");
  });

  it("goes to the same day on daily candles, which start at midnight UTC", async () => {
    vi.stubEnv("TZ", "Asia/Bangkok");
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1d");

    await goTo("2024-08-05");

    expect(leftEdge()).toBe("2024-08-05T00:00");
  });

  it("keeps the zoom and the address when going to a date", async () => {
    await openPage("/chart");
    const normalWidth = opened.canvas?.candleWidth ?? Number.NaN;
    const address = window.location.search;
    await zoomIn();

    await goTo("2024-08-05");

    expect(opened.canvas?.candleWidth).toBeCloseTo(2 * normalWidth);
    expect(window.location.search).toBe(address);
  });

  it("starts Go to at the left edge at the newest candles too", async () => {
    await openPage("/chart");
    await click("Go to a date");

    const date = screen.getByLabelText<HTMLInputElement>("Date");

    // 100 candles of an hour back.
    expect(date.value).toBe("2026-12-24");
    expect(date.required).toBe(true);
    expect(date.min).toBe("2022-01-01");
  });

  it("starts Go to at a day it accepts, also when the first candle opens a day earlier", async () => {
    vi.stubEnv("TZ", "Asia/Bangkok");
    await openYoungCoin("2026-08-05T17:30Z");

    await click("Go to a date");

    const date = screen.getByLabelText<HTMLInputElement>("Date");
    expect(date.min).toBe("2026-08-06");
    expect(date.value).toBe("2026-08-06");
  });

  it("ignores the date in an old link, and takes it out of the address", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&from=2025-03-10T00:00Z");

    expect(window.location.search).toBe(
      "?coin=BTCUSDT&market=perp&timeframe=1h",
    );
    expect(readValues()).toContain("28 Dec 2026");
  });

  it("keeps the place it has moved to when switching timeframe or coin", async () => {
    await openPage("/chart");
    await goTo("2025-03-10");
    await drag(-100);

    await chooseTimeframe("4h");
    expect(leftEdge()).toBe("2025-03-05T20:00");

    await chooseEth();
    expect(leftEdge()).toBe("2025-03-05T20:00");
  });

  it("isn't pulled back when Next.js reports an old address late", async () => {
    await openPage("/chart");
    await goTo("2025-03-10");
    addressDelayMs = 100;
    await chooseTimeframe("4h");
    await drag(-100);

    await wait(3 * addressDelayMs);

    // 100 candles of 4 hours back.
    expect(leftEdge()).toBe("2025-02-21T08:00");
  });

  it("makes a step for Back of a coin, not of a timeframe or a date", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    const stepsBefore = window.history.length;

    await chooseTimeframe("1d");
    expect(window.history.length).toBe(stepsBefore);

    await goTo("2024-08-05");
    await click("Newest candle");
    expect(window.history.length).toBe(stepsBefore);

    await openPicker();
    await click("ETH/USDT Futures", screen.getByRole("dialog"));
    expect(window.history.length).toBe(stepsBefore + 1);
  });

  it("stays at the same date when Back opens the coin before", async () => {
    await openPage("/chart");
    const btcAddress = window.location.search;
    await chooseEth();
    await goTo("2024-08-05");

    goToAddress(`/chart${btcAddress}`);
    await wait(0);

    expect(screen.getByRole("heading", { name: /BTC/ })).toBeTruthy();
    expect(leftEdge()).toBe("2024-08-05T00:00");
  });

  it.each([
    ["has no candles yet", { history: null, lastPrice: null }],
    [
      "stopped trading before it",
      {
        isTrading: false,
        history: {
          oldestOpenTime: Date.parse("2022-01-01T00:00Z"),
          newestOpenTime: Date.parse("2024-01-31T00:00Z"),
        },
      },
    ],
  ])("keeps the date through a coin that %s", async (_case, changes) => {
    await openPage("/chart", [btc, { ...eth, ...changes }]);
    const btcAddress = window.location.search;
    await goTo("2025-02-01");
    await chooseEth();

    goToAddress(`/chart${btcAddress}`);
    await wait(0);

    expect(leftEdge()).toBe("2025-02-01T00:00");
  });

  it("shows nothing of the last coin after Back and Forward to one without candles", async () => {
    const newCoin = instrument({
      id: 4,
      symbol: "NEWUSDT",
      baseAsset: "NEW",
      history: null,
    });
    await openPage("/chart?coin=BTCUSDT&market=perp", [btc, newCoin]);
    await openPicker();
    await click("NEW/USDT Futures", screen.getByRole("dialog"));
    const newCoinAddress = window.location.search;
    goToAddress("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    await wait(0);
    expect(readValues()).toContain("close");

    goToAddress(newCoinAddress);
    await wait(0);
    await drag(-100);

    expect(readValues()).toBe("No candles");
    expect(window.location.search).toBe(newCoinAddress);
  });

  it("resets the chart from the right-click menu", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");

    const isBrowserMenuShown = fireEvent.contextMenu(screen.getByRole("img"));
    await click("Reset chart");

    expect(isBrowserMenuShown).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(readValues()).toContain("28 Dec 2026");
  });

  it("closes the right-click menu with a click beside it", async () => {
    await openPage("/chart");
    fireEvent.contextMenu(screen.getByRole("img"));

    fireEvent.click(screen.getByRole("dialog"));

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens no menu on a long press, which reads a candle", async () => {
    await openPage("/chart");

    const isBrowserMenuShown = fireEvent(
      screen.getByRole("img"),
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

    expect(readValues()).toContain("28 Dec 2026");
    expect(screen.queryByRole("button", { name: "Newest candle" })).toBeNull();
  });

  it("resets the zoom too", async () => {
    await openPage("/chart");
    await drag(-100);
    const oneScreenBack = leftEdge();
    await zoomIn();

    await resetChart();
    await drag(-100);

    expect(leftEdge()).toBe(oneScreenBack);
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
      expect(screen.getByRole("img").ariaLabel).toContain("BTC");
    });

    it("loads nothing more once the page is left", async () => {
      await chooseTimeframe("4h");
      await goTo("2024-08-05");
      vi.mocked(listCandles).mockClear();

      goToAddress("/home");
      await wait(3 * addressDelayMs);

      expect(listCandles).not.toHaveBeenCalled();
    });

    it("loads nothing for a new coin list once the page is left", async () => {
      vi.mocked(listCandles).mockClear();

      goToAddress("/home");
      await sendCoins([coinSavedUntil(NOW + MINUTE_MS)]);

      expect(listCandles).not.toHaveBeenCalled();
    });

    it("resets the timeframe just chosen", async () => {
      await goTo("2024-08-05");
      await chooseTimeframe("1d");
      await resetChart();
      expect(opened.canvas?.rules?.timeframe).toBe("1d");
      await wait(3 * addressDelayMs);

      expect(window.location.search).toContain("timeframe=1d");
      expect(readValues()).toContain("28 Dec 2026");
    });

    it("goes to the newest candle of the coin just chosen", async () => {
      await goTo("2024-08-05");
      await chooseEth();

      await click("Newest candle");
      await wait(3 * addressDelayMs);

      expect(window.location.search).toBe(
        "?coin=ETHUSDT&market=perp&timeframe=1h",
      );
      expect(readValues()).toContain("28 Dec 2026");
    });
  });

  it("stays where it is after a link that says the same in another order", async () => {
    await openPage("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    const address = window.location.search;
    await goTo("2024-08-05");

    goToAddress("/chart?timeframe=1h&market=perp&coin=BTCUSDT");
    await wait(0);

    expect(window.location.search).toBe(address);
    expect(leftEdge()).toBe("2024-08-05T00:00");
  });

  it("tries again on its own when loading new candles failed", async () => {
    await openPage("/chart");
    const grownCoin = coinSavedUntil(NOW + MINUTE_MS);
    vi.mocked(listCandles).mockRejectedValue(apiError(500, "internal_error"));
    await sendCoins([grownCoin]);
    expect(screen.getByText("Not updating.")).toBeTruthy();

    candlesAreSaved();
    await sendCoins([grownCoin]);

    expect(screen.queryByText("Not updating.")).toBeNull();
  });
});

describe("keyboard shortcuts", () => {
  const noCandles = { ...eth, history: null, lastPrice: null };

  it("switch the timeframe, in the order of the buttons", async () => {
    await openPage("/chart");

    for (const [index, timeframe] of TIMEFRAMES.entries()) {
      await press(String(index + 1));
      expect(window.location.search).toContain(`timeframe=${timeframe}`);
    }
  });

  it.each([
    ["/", "Choose a coin"],
    ["g", "Go to"],
    ["?", "Keyboard shortcuts"],
  ])("open a window with %s: %s", async (key, name) => {
    await openPage("/chart");

    await press(key);

    expect(screen.getByRole("dialog", { name })).toBeTruthy();
  });

  it("reset the chart with R, and its zoom", async () => {
    await openPage("/chart");
    const normalWidth = opened.canvas?.candleWidth ?? 0;
    await goTo("2025-03-01");
    await zoomIn();

    await press("r");

    expect(readValues()).toContain("28 Dec 2026");
    expect(opened.canvas?.candleWidth).toBeCloseTo(normalWidth);
  });

  it("go to the newest candle with End, and keep the zoom", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");
    await zoomIn();
    const candleWidth = opened.canvas?.candleWidth ?? 0;

    await press("End");

    expect(readValues()).toContain("28 Dec 2026");
    expect(opened.canvas?.candleWidth).toBeCloseTo(candleWidth);
  });

  it("move to older candles with the left arrow, and back with the right one", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");

    await press("ArrowLeft");
    expect(leftEdge() < "2025-03-01").toBe(true);

    await press("ArrowRight");
    expect(leftEdge()).toBe("2025-03-01T00:00");
  });

  it("zoom in with + and out with -", async () => {
    await openPage("/chart");
    const candleWidth = opened.canvas?.candleWidth ?? 0;

    await press("+");
    expect(opened.canvas?.candleWidth).toBeGreaterThan(candleWidth);

    await press("-");
    await press("-");
    expect(opened.canvas?.candleWidth).toBeLessThan(candleWidth);
  });

  it("move a tenth of the screen with each arrow press", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");
    const { from, to } = visibleRange();

    await press("ArrowLeft");

    expect(from - visibleRange().from).toBeCloseTo((to - from) / 10);
  });

  it.each([
    "ArrowLeft",
    "ArrowRight",
    "+",
    "-",
  ])("go on while %s is held", async (key) => {
    await openPage("/chart");
    await goTo("2025-03-01");
    await press(key);
    const afterOnePress = visibleRange();

    await press(key, { repeat: true });

    expect(visibleRange()).not.toEqual(afterOnePress);
  });

  it("leave a held key to the browser after Ctrl is let go", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");
    const range = visibleRange();

    expect(await press("ArrowLeft", { ctrlKey: true })).toBe(true);
    expect(await press("ArrowLeft", { repeat: true })).toBe(true);

    expect(visibleRange()).toEqual(range);
  });

  it("stop going on once a window opens", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");
    await press("ArrowLeft");
    await openMenu();
    const range = visibleRange();

    await press("ArrowLeft", { repeat: true });

    expect(visibleRange()).toEqual(range);
  });

  it("reset the chart once, however long R is held", async () => {
    await openPage("/chart");
    await press("r");
    const changeCount = opened.canvas?.changes.length;

    await press("r", { repeat: true });

    expect(opened.canvas?.changes).toHaveLength(changeCount ?? 0);
  });

  it("never type a held key into the window it opened", async () => {
    await openPage("/chart");
    const isFirstTyped = await press("/");
    const searchBox = screen.getByRole("searchbox");

    const isRepeatTyped = await press("/", { repeat: true }, searchBox);
    expect([isFirstTyped, isRepeatTyped]).toEqual([false, false]);

    expect(await press("/", {}, searchBox)).toBe(true);
  });

  it.each([
    ["the coin window", () => press("/")],
    ["the right-click menu", openMenu],
  ])("do nothing in %s", async (_window, openWindow) => {
    await openPage("/chart");
    await openWindow();
    const addressBefore = window.location.search;

    const isLeftAlone = await press("1", {}, screen.getByRole("dialog"));

    expect(isLeftAlone).toBe(true);
    expect(window.location.search).toBe(addressBefore);
  });

  it("leave Ctrl+R to the browser", async () => {
    await openPage("/chart");
    await goTo("2025-03-01");

    expect(await press("r", { ctrlKey: true })).toBe(true);
    expect(leftEdge()).toBe("2025-03-01T00:00");
  });

  it.each([
    "g",
    "r",
    "End",
  ])("keep the date and open nothing with %s on a coin without candles", async (key) => {
    await openPage("/chart", [btc, noCandles]);
    const btcAddress = window.location.search;
    await goTo("2025-02-01");
    await chooseEth();

    await press(key);
    goToAddress(`/chart${btcAddress}`);
    await wait(0);

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(leftEdge()).toBe("2025-02-01T00:00");
  });

  it("go on working after Back to a coin without candles closed Go to", async () => {
    await openPage("/chart", [btc, noCandles]);
    await chooseEth();
    const ethAddress = window.location.search;
    goToAddress("/chart?coin=BTCUSDT&market=perp&timeframe=1h");
    await wait(0);
    await press("g");

    goToAddress(ethAddress);
    await wait(0);
    await press("6");

    expect(window.location.search).toContain("timeframe=1d");
  });

  it("are all in the help window, with what the mouse does", async () => {
    await openPage("/chart");
    await openMenu();
    await click("Keyboard shortcuts");

    const help = within(
      screen.getByRole("dialog", { name: "Keyboard shortcuts" }),
    );
    for (const { keyLabel, name } of SHORTCUTS) {
      const line = help.getByText(keyLabel, { selector: "kbd" }).closest("div");
      expect(line?.textContent).toBe(`${keyLabel}${name}`);
    }
    for (const { input, name } of MOUSE_MOVES) {
      const line = help.getByText(input).closest("div");
      expect(line?.textContent).toBe(`${input}${name}`);
    }
  });

  it("open the help window with ?, and close it with the next press, not by holding it", async () => {
    await openPage("/chart");

    await press("?");
    await press("?", { repeat: true });
    await press("?", { ctrlKey: true });
    await press("?", { altKey: true });
    await press("?", { metaKey: true });
    await press("x");
    expect(
      screen.getByRole("dialog", { name: "Keyboard shortcuts" }),
    ).toBeTruthy();

    await press("?", {}, screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    await press("?");
    expect(
      screen.getByRole("dialog", { name: "Keyboard shortcuts" }),
    ).toBeTruthy();
  });

  it("start on the title of the help window, not on its close button", async () => {
    await openPage("/chart");

    await press("?");

    const title = screen.getByRole("heading", { name: "Keyboard shortcuts" });
    expect(document.activeElement).toBe(title);
  });

  it("close the help window with its button", async () => {
    await openPage("/chart");
    await press("?");

    await click("Close");

    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("are shown beside the lines of the right-click menu", async () => {
    await openPage("/chart");

    await openMenu();

    const menu = screen.getByRole("dialog", { name: "Chart options" });
    expect(menu.textContent).toBe("Reset chartRKeyboard shortcuts?");
  });

  it("stop once the page is left", async () => {
    await openPage("/chart");
    cleanup();

    expect(await press("1")).toBe(true);
  });
});

async function openPage(
  address: string,
  instruments?: Instrument[],
): Promise<void> {
  if (instruments) {
    coinsAre(instruments);
  }
  goToAddress(address);
  reportedAddress = window.location.search;
  renderWithQueryClient(<ChartScreen />);
  await wait(0);
}

/** What our server answers from now on, both ways. */
function coinsAre(instruments: Instrument[]): void {
  backend.coins = instruments;
  vi.mocked(listInstruments).mockImplementation(async () => instruments);
}

/** Our server tells the open page about a change. */
async function sendCoins(instruments: Instrument[]): Promise<void> {
  coinsAre(instruments);
  act(() => backend.socket.sendCoins(instruments));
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
  await goTo("2026-08-06");
  await drag(-100);
}

async function wait(milliseconds: number): Promise<void> {
  await act(() => vi.advanceTimersByTimeAsync(milliseconds + 20));
}

async function click(
  name: string | RegExp,
  inside = document.body,
): Promise<void> {
  fireEvent.click(within(inside).getByRole("button", { name }));
  await wait(0);
}

/** By this many candles: negative goes to older ones. */
async function drag(candleCount: number): Promise<void> {
  act(() => opened.canvas?.drag(candleCount));
  await wait(0);
}

async function zoomIn(): Promise<void> {
  const { from, to } = opened.canvas?.visibleRange ?? { from: 0, to: 0 };
  act(() => opened.canvas?.moveByHand({ from: (from + to) / 2, to }));
  await wait(0);
}

/** Returns whether the browser may still do something with the key, such as type it. */
async function press(
  key: string,
  init: KeyboardEventInit = {},
  target: Element = document.body,
): Promise<boolean> {
  const isLeftAlone = fireEvent.keyDown(target, { key, ...init });
  await wait(0);
  return isLeftAlone;
}

async function openMenu(): Promise<void> {
  fireEvent.contextMenu(screen.getByRole("img"));
  await wait(0);
}

async function resetChart(): Promise<void> {
  fireEvent.contextMenu(screen.getByRole("img"));
  await click("Reset chart");
}

async function openPicker(): Promise<void> {
  await click(/^BTC\/USDT/);
}

/** The buttons are there twice: on top, and at the bottom for phones. */
async function chooseTimeframe(timeframe: Timeframe): Promise<void> {
  const [button] = screen.getAllByRole("button", { name: timeframe });
  fireEvent.click(button as Node);
  await wait(0);
}

async function chooseEth(): Promise<void> {
  await openPicker();
  await click("ETH/USDT Futures", screen.getByRole("dialog"));
}

async function goTo(day: string): Promise<void> {
  await click("Go to a date");
  fireEvent.change(screen.getByLabelText("Date"), { target: { value: day } });
  await click("Go");
}

/** The first candle on screen, in UTC. */
function leftEdge(): string {
  const openTime = opened.canvas?.edges.left ?? Number.NaN;
  return new Date(openTime).toISOString().slice(0, 16);
}

function visibleRange(): VisibleRange {
  return opened.canvas?.visibleRange ?? { from: 0, to: 0 };
}

/** The candle a screen reader reads. */
function readValues(): string {
  return screen.getByRole("img").getAttribute("aria-description") ?? "";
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
