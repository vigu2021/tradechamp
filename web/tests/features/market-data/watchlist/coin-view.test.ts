import { expect, it } from "vitest";

import {
  coinsInView,
  FIRST_VIEW,
} from "@/features/market-data/watchlist/coin-view";
import { watchedInstrument } from "@/tests/features/market-data/builders";

it("puts the longest history first, and coins without prices last", () => {
  const waiting = watchedInstrument({ history: null });
  const young = watchedInstrument({
    history: { oldestOpenTime: 50, newestOpenTime: 100 },
  });
  const old = watchedInstrument({
    history: { oldestOpenTime: 0, newestOpenTime: 100 },
  });

  expect(
    coinsInView([waiting, young, old], { ...FIRST_VIEW, order: "history" }),
  ).toEqual([old, young, waiting]);
});
