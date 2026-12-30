import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { WatchedInstrument } from "@/features/market-data/types";
import {
  statusDetail,
  statusLabel,
} from "@/features/market-data/watchlist/status-label";
import { watchedInstrument } from "@/tests/features/market-data/builders";

const NOW = Date.parse("2026-12-28T18:00:30Z");

beforeEach(() => {
  vi.stubEnv("TZ", "UTC");
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("statusLabel", () => {
  it.each<[string, Partial<WatchedInstrument>]>([
    ["Waiting", { status: "waiting" }],
    ["Loading, 40%", { status: "loading", loadedPercent: 40 }],
    ["Up to date", { status: "up_to_date" }],
    ["Behind", { status: "behind" }],
    ["Not trading", { status: "not_trading" }],
    ["Problem, trying again", { status: "failed" }],
    ["Not updating", { status: "not_updating" }],
  ])("%s", (label, changes) => {
    expect(statusLabel(watchedInstrument(changes))).toBe(label);
  });
});

describe("statusDetail", () => {
  it.each<[string, WatchedInstrument["status"], string]>([
    ["Chart opens when done", "loading", "2026-12-28T17:00Z"],
    ["Updated just now", "up_to_date", "2026-12-28T17:59Z"],
    ["Updated just now", "up_to_date", "2026-12-28T18:05Z"],
    ["Updated 1 minute ago", "up_to_date", "2026-12-28T17:58Z"],
    ["Updated 12 minutes ago", "behind", "2026-12-28T17:47Z"],
    ["Updated 3 hours ago", "not_updating", "2026-12-28T14:30Z"],
    ["Updated 2 days ago", "failed", "2026-12-26T12:00Z"],
    ["Prices kept to Nov 2022", "not_trading", "2022-11-13T12:00Z"],
  ])("%s: %s, newest price %s", (detail, status, newestOpenTime) => {
    const history = {
      oldestOpenTime: Date.parse("2021-12-31T15:30Z"),
      newestOpenTime: Date.parse(newestOpenTime),
    };

    expect(statusDetail(watchedInstrument({ status, history }), NOW)).toBe(
      detail,
    );
  });

  it.each<[string | null, WatchedInstrument["status"]]>([
    ["Starts in a moment", "waiting"],
    [null, "failed"],
  ])("without prices: %s", (detail, status) => {
    const coin = watchedInstrument({ status, history: null });

    expect(statusDetail(coin, NOW)).toBe(detail);
  });
});
