import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  coinTimeline,
  historyStretch,
  yearMarks,
} from "@/features/market-data/watchlist/timeline";
import { watchedInstrument } from "@/tests/features/market-data/builders";

const NOW = Date.parse("2026-01-01T00:00Z");

beforeEach(() => {
  vi.stubEnv("TZ", "UTC");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

it("starts at the oldest price of any coin", () => {
  const coins = ["2023-05-01", "2022-01-01"].map((oldestDay) =>
    watchedInstrument({
      history: { oldestOpenTime: Date.parse(oldestDay), newestOpenTime: NOW },
    }),
  );

  expect(coinTimeline(coins, NOW)).toEqual({
    start: Date.parse("2022-01-01"),
    end: NOW,
  });
});

it("covers five years while no coin has prices", () => {
  expect(coinTimeline([watchedInstrument({ history: null })], NOW)).toEqual({
    start: Date.parse("2021-01-01"),
    end: NOW,
  });
});

it("shows where a history starts and stops", () => {
  const history = { oldestOpenTime: 200, newestOpenTime: 700 };

  expect(historyStretch(history, { start: 0, end: 1000 })).toEqual({
    left: 20,
    width: 50,
  });
});

it("stays inside when this computer's clock runs behind", () => {
  const history = { oldestOpenTime: 0, newestOpenTime: 1100 };

  expect(historyStretch(history, { start: 0, end: 1000 })).toEqual({
    left: 0,
    width: 100,
  });
});

it("marks the years, but none that would touch the labels at the ends", () => {
  const timeline = {
    start: Date.parse("2021-12-15T00:00Z"),
    end: Date.parse("2026-02-01T00:00Z"),
  };

  expect(yearMarks(timeline).map(({ year }) => year)).toEqual([
    2023, 2024, 2025,
  ]);
});
