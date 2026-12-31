import {
  act,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  addToWatchlist,
  listAvailablePairs,
  listWatchlist,
  removeFromWatchlist,
} from "@/features/watchlist/api";
import { WatchlistScreen } from "@/features/watchlist/components/watchlist-screen";
import type { WatchedInstrument } from "@/features/watchlist/types";
import type { TradingPair } from "@/lib/coins";
import { watchedInstrument } from "@/tests/features/watchlist/builders";
import { apiError } from "@/tests/support/api-error";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/watchlist/api");

/** The page asks every 5 seconds, and the answer needs a moment to show. */
const ONE_REFRESH_MS = 5100;
const btc = watchedInstrument();
const sol = watchedInstrument({
  id: 2,
  symbol: "SOLUSDT",
  baseAsset: "SOL",
  isReady: false,
  status: "loading",
  loadedPercent: 40,
});

/** What the backend has saved: adding and removing change it, and each refresh reads it. */
let savedCoins: WatchedInstrument[];

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  HTMLElement.prototype.scrollTo = vi.fn();
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function close() {
    this.open = false;
  };
  savedCoins = [btc, sol];
  vi.mocked(listWatchlist).mockImplementation(async () => savedCoins);
  vi.mocked(listAvailablePairs).mockResolvedValue([
    pair("RESOLV"),
    pair("SOLV"),
    pair("SOL"),
    pair("BTC"),
  ]);
  vi.mocked(addToWatchlist).mockImplementation(async (added) => {
    savedCoins = [
      ...savedCoins,
      watchedInstrument({ ...added, id: 3, status: "waiting", history: null }),
    ];
  });
  vi.mocked(removeFromWatchlist).mockImplementation(async (removedId) => {
    savedCoins = savedCoins.filter(({ id }) => id !== removedId);
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe("the list", () => {
  it("links only a ready coin to its chart", async () => {
    await openPage();

    expect(
      screen
        .getByRole("link", { name: "BTC/USDT Futures chart" })
        .getAttribute("href"),
    ).toBe("/chart?coin=BTCUSDT&market=perp");
    expect(coinNames()).toEqual(["SOL", "BTC"]);
    expect(screen.getAllByRole("link")).toHaveLength(1);

    await click("Options for BTC/USDT Futures");
    expect(
      screen.getByRole("link", { name: "Open chart" }).getAttribute("href"),
    ).toBe("/chart?coin=BTCUSDT&market=perp");
  });

  it("moves a coin's progress by itself", async () => {
    await openPage();
    expect(screen.getByText("Loading, 40%")).toBeTruthy();

    savedCoins = [btc, { ...sol, loadedPercent: 41 }];
    await wait(ONE_REFRESH_MS);

    expect(screen.getByText("Loading, 41%")).toBeTruthy();
  });

  it("without coins still lets you add one", async () => {
    savedCoins = [];
    await openPage();

    expect(screen.getByText("No coins yet.")).toBeTruthy();
    expect(button("Add coin")).toBeTruthy();
  });

  it("says so when it doesn't load, until you try again", async () => {
    vi.mocked(listWatchlist).mockRejectedValueOnce(
      apiError(500, "internal_error"),
    );
    await openPage();
    await wait(ONE_REFRESH_MS);
    expect(screen.getByRole("alert").textContent).toBe(
      "Something went wrong. Request ID: req-1",
    );
    expect(screen.queryByText("No coins yet.")).toBeNull();

    await click("Try again");

    expect(screen.getByText("BTC")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the last list when a refresh fails", async () => {
    await openPage();

    vi.mocked(listWatchlist).mockRejectedValueOnce(
      apiError(500, "internal_error"),
    );
    await wait(ONE_REFRESH_MS);
    expect(screen.getByText("Couldn't refresh the list.")).toBeTruthy();
    expect(screen.getByText("BTC")).toBeTruthy();

    await wait(ONE_REFRESH_MS);
    expect(screen.queryByText("Couldn't refresh the list.")).toBeNull();
  });
});

it("closes a coin's menu when the page scrolls", async () => {
  await openPage();
  await click("Options for BTC/USDT Futures");
  expect(screen.getByRole("dialog")).toBeTruthy();

  fireEvent.scroll(window);

  expect(screen.queryByRole("dialog")).toBeNull();
});

it("closes a coin's menu when a refresh moves the coin", async () => {
  await openPage();
  await click("Options for BTC/USDT Futures");

  savedCoins = [btc, { ...sol, status: "up_to_date" }];
  await wait(ONE_REFRESH_MS);

  expect(coinNames()).toEqual(["BTC", "SOL"]);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("marks where trading stopped, also while the worker is down", async () => {
  savedCoins = [
    { ...btc, isTrading: false, status: "not_updating" },
    { ...sol, status: "not_updating" },
  ];
  await openPage();

  const [stoppedBar, tradingBar] = screen.getAllByRole("img");
  expect(stoppedBar?.getAttribute("aria-label")).toMatch(
    /when trading stopped$/,
  );
  expect(stoppedBar?.querySelector(".bg-error")).toBeTruthy();
  expect(tradingBar?.querySelector(".bg-error")).toBeNull();
});

describe("filtering and sorting", () => {
  const eth = watchedInstrument({
    id: 3,
    symbol: "ETHUSDT",
    baseAsset: "ETH",
    status: "behind",
  });

  beforeEach(() => {
    savedCoins = [btc, sol, eth];
  });

  it("puts problems first, then loading coins", async () => {
    await openPage();

    expect(coinNames()).toEqual(["ETH", "SOL", "BTC"]);
  });

  it("shows one status, and counts the others", async () => {
    await openPage();

    await click("Needs a look 1");

    expect(coinNames()).toEqual(["ETH"]);
    expect(button("Needs a look 1").getAttribute("aria-pressed")).toBe("true");
    expect(button("All 3")).toBeTruthy();
  });

  it("says when no coin has the status, until you show all", async () => {
    savedCoins = [btc];
    await openPage();

    await click("Loading 0");
    expect(screen.getByText("No coins match this filter.")).toBeTruthy();

    await click("Show all coins");
    expect(coinNames()).toEqual(["BTC"]);
  });

  it("sorts by name", async () => {
    await openPage();

    await choose("Sort by", "name");

    expect(coinNames()).toEqual(["BTC", "ETH", "SOL"]);
  });
});

it("says once that the worker is down", async () => {
  savedCoins = [btc, sol].map((coin) => ({ ...coin, status: "not_updating" }));
  await openPage();

  expect(screen.getByRole("alert").textContent).toBe(
    "No coin is updating: the worker isn't responding.",
  );
});

describe("adding a coin", () => {
  it("shows the best match first, and which coins you have", async () => {
    await openSearch("sol/");

    expect(foundCoins()).toEqual([
      "SOL/USDT FuturesAdded",
      "SOLV/USDT FuturesAdd",
      "RESOLV/USDT FuturesAdd",
    ]);
    expect(button("Added SOL/USDT Futures").disabled).toBe(true);
  });

  it("shows nothing before you search, and at most 50 coins after", async () => {
    vi.mocked(listAvailablePairs).mockResolvedValue(
      Array.from({ length: 60 }, (_empty, index) => pair(`COIN${index}`)),
    );
    await openSearch("");
    expect(foundCoins()).toEqual([]);

    await search("coin");

    expect(foundCoins()).toHaveLength(50);
  });

  it("adds it, and stays open for the next one", async () => {
    await openSearch("sol");

    await click("Add SOLV/USDT Futures");

    expect(vi.mocked(addToWatchlist).mock.calls[0]?.[0]).toEqual(pair("SOLV"));
    expect(button("Added SOLV/USDT Futures").disabled).toBe(true);
    expect(screen.getByText("Waiting")).toBeTruthy();

    await click("Done");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each([
    [
      apiError(409, "symbol_not_trading"),
      "This coin isn't available on Binance right now.",
    ],
    [apiError(503, "exchange_unavailable"), "Can't reach Binance right now."],
    [
      apiError(503, "exchange_unavailable", { retryAfterSeconds: 30 }),
      "Binance asks us to slow down. Try again in 30 seconds.",
    ],
  ])("says why it didn't work: %s", async (error, message) => {
    vi.mocked(addToWatchlist).mockRejectedValueOnce(error);
    await openSearch("solv");

    await click("Add SOLV/USDT Futures");
    expect(screen.getByText(message)).toBeTruthy();

    await click("Add SOLV/USDT Futures");
    expect(screen.queryByText(message)).toBeNull();
    expect(button("Added SOLV/USDT Futures")).toBeTruthy();
  });

  it("counts as pending until the list shows it", async () => {
    await openSearch("solv");
    const refreshed = Promise.withResolvers<WatchedInstrument[]>();
    vi.mocked(listWatchlist).mockReturnValueOnce(refreshed.promise);

    await click("Add SOLV/USDT Futures");
    expect(button("Add SOLV/USDT Futures").disabled).toBe(true);

    refreshed.resolve(savedCoins);
    await wait(0);
    expect(button("Added SOLV/USDT Futures").disabled).toBe(true);
  });

  it("goes back to the top of the results for a new search", async () => {
    await openSearch("s");
    vi.mocked(HTMLElement.prototype.scrollTo).mockClear();

    await search("so");

    expect(HTMLElement.prototype.scrollTo).toHaveBeenCalledWith({ top: 0 });
  });

  it("says at once that it didn't work, even while the refresh hangs", async () => {
    await openSearch("btc");
    savedCoins = [];
    await wait(ONE_REFRESH_MS);
    vi.mocked(addToWatchlist).mockRejectedValueOnce(
      apiError(503, "exchange_unavailable"),
    );
    vi.mocked(listWatchlist).mockReturnValue(new Promise(() => {}));

    await click("Add BTC/USDT Futures");

    expect(screen.getByText("Can't reach Binance right now.")).toBeTruthy();
    expect(button("Add BTC/USDT Futures").disabled).toBe(false);
  });

  it("shows a coin as added when it was saved but the answer got lost", async () => {
    vi.mocked(addToWatchlist).mockImplementationOnce(async (added) => {
      savedCoins = [...savedCoins, watchedInstrument({ ...added, id: 3 })];
      throw apiError(500, "internal_error");
    });
    await openSearch("solv");

    await click("Add SOLV/USDT Futures");

    expect(button("Added SOLV/USDT Futures")).toBeTruthy();
    expect(foundCoins()).toEqual([
      "SOLV/USDT FuturesAdded",
      "RESOLV/USDT FuturesAdd",
    ]);
  });

  it("says when nothing is found", async () => {
    await openSearch("zzz");

    expect(screen.getByText("No coins found.")).toBeTruthy();
  });

  it("says when Binance can't be reached, until it can", async () => {
    vi.mocked(listAvailablePairs).mockRejectedValueOnce(
      apiError(503, "exchange_unavailable"),
    );
    await openSearch("btc");
    expect(screen.getByText("Can't reach Binance right now.")).toBeTruthy();

    await click("Try again");

    expect(foundCoins()).toEqual(["BTC/USDT FuturesAdded"]);
  });
});

describe("removing a coin", () => {
  it("asks first, and Cancel keeps it", async () => {
    await openPage();

    await openRemoveQuestion();
    expect(dialog().getByText("Its history is kept.")).toBeTruthy();
    await click("Cancel");

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(removeFromWatchlist).not.toHaveBeenCalled();
  });

  it("removes it once confirmed", async () => {
    await openPage();

    await openRemoveQuestion();
    await click("Remove");

    expect(vi.mocked(removeFromWatchlist).mock.calls[0]?.[0]).toBe(sol.id);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByText("SOL")).toBeNull();
    expect(screen.getByText("BTC")).toBeTruthy();
  });

  it("warns that a coin Binance doesn't trade can't be added back", async () => {
    savedCoins = [{ ...sol, isTrading: false, status: "not_updating" }];
    await openPage();

    await openRemoveQuestion();

    expect(
      dialog().getByText(
        "Binance doesn't trade SOL/USDT Futures right now. If you remove it, you can't add it back unless Binance trades it again.",
      ),
    ).toBeTruthy();
  });

  it("stops asking once the coin is gone, also if it comes back", async () => {
    await openPage();
    await openRemoveQuestion();

    savedCoins = [btc];
    await wait(ONE_REFRESH_MS);
    expect(screen.queryByRole("dialog")).toBeNull();

    savedCoins = [btc, sol];
    await wait(ONE_REFRESH_MS);
    expect(screen.getByText("SOL")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says when it didn't work, and stays open to try again", async () => {
    vi.mocked(removeFromWatchlist).mockRejectedValueOnce(
      apiError(503, "service_unavailable"),
    );
    await openPage();

    await openRemoveQuestion();
    await click("Remove");
    expect(dialog().getByText("Service unavailable, try again.")).toBeTruthy();

    await click("Remove");
    expect(screen.queryByText("SOL")).toBeNull();
  });
});

function pair(baseAsset: string): TradingPair {
  return {
    symbol: `${baseAsset}USDT`,
    baseAsset,
    quoteAsset: "USDT",
    market: "perp",
  };
}

async function openPage(): Promise<void> {
  renderWithQueryClient(<WatchlistScreen />);
  await wait(0);
}

async function openRemoveQuestion(): Promise<void> {
  await click("Options for SOL/USDT Futures");
  await click("Remove");
}

async function choose(label: string, value: string): Promise<void> {
  fireEvent.change(screen.getByRole("combobox", { name: label }), {
    target: { value },
  });
  await wait(0);
}

async function openSearch(text: string): Promise<void> {
  await openPage();
  await click("Add coin");
  await search(text);
}

async function search(text: string): Promise<void> {
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: text } });
  await wait(0);
}

async function click(name: string): Promise<void> {
  fireEvent.click(button(name));
  await wait(0);
}

async function wait(milliseconds: number): Promise<void> {
  await act(() => vi.advanceTimersByTimeAsync(milliseconds));
}

function button(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name });
}

function dialog() {
  return within(screen.getByRole("dialog"));
}

function foundCoins(): (string | null)[] {
  return dialog()
    .queryAllByRole("listitem")
    .map((item) => item.textContent);
}

/** From top to bottom. */
function coinNames(): (string | undefined)[] {
  return screen
    .getAllByRole("listitem")
    .map((row) => row.textContent?.split(" ")[0]);
}
