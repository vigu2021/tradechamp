import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { WatchedInstrument } from "@/features/market-data/types";
import {
  historyLabel,
  statusLabel,
} from "@/features/market-data/watchlist/status-label";
import { watchedInstrument } from "@/tests/features/market-data/builders";

const NOW = Date.parse("2026-12-28T18:00Z");
const TODAY = {
  oldestOpenTime: Date.parse("2021-12-31T15:30Z"),
  newestOpenTime: Date.parse("2026-12-28T14:05Z"),
};
const YESTERDAY = {
  ...TODAY,
  newestOpenTime: Date.parse("2026-12-27T18:00Z"),
};

beforeEach(() => {
  vi.stubEnv("TZ", "UTC");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("statusLabel", () => {
  it.each<[string, Partial<WatchedInstrument>]>([
    ["Waiting to load", { status: "waiting", history: null }],
    ["Loading, 40%", { status: "loading", loadedPercent: 40 }],
    ["Up to date", { status: "up_to_date" }],
    ["Behind, newest price 14:05", { status: "behind", history: TODAY }],
    [
      "Behind, newest price 27 Dec 2026, 18:00",
      { status: "behind", history: YESTERDAY },
    ],
    ["Not trading on Binance", { status: "not_trading" }],
    [
      "Problem, trying again. Newest price 14:05",
      { status: "failed", history: TODAY },
    ],
    ["Problem, trying again", { status: "failed", history: null }],
    ["Not updating: the worker isn't responding", { status: "not_updating" }],
  ])("%s", (label, changes) => {
    expect(statusLabel(watchedInstrument(changes), NOW)).toBe(label);
  });
});

describe("historyLabel", () => {
  it("says since when there is history", () => {
    expect(historyLabel(watchedInstrument({ history: TODAY }))).toBe(
      "Since Dec 2021",
    );
  });

  it("is nothing without candles", () => {
    expect(historyLabel(watchedInstrument({ history: null }))).toBeNull();
  });
});
