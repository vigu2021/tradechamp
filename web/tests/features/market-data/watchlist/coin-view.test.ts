import { expect, it } from "vitest";

import {
  coinsInView,
  FIRST_VIEW,
} from "@/features/market-data/watchlist/coin-view";
import { watchedInstrument } from "@/tests/features/market-data/builders";

it("puts the longest history first, and coins without prices last", () => {
  const waiting = watchedInstrument({ history: null });
  const oneCandle = watchedInstrument({
    history: { oldestOpenTime: 10, newestOpenTime: 10 },
  });
  const stoppedEarly = watchedInstrument({
    history: { oldestOpenTime: 0, newestOpenTime: 20 },
  });
  const longest = watchedInstrument({
    history: { oldestOpenTime: 50, newestOpenTime: 100 },
  });

  expect(
    coinsInView([waiting, oneCandle, stoppedEarly, longest], {
      ...FIRST_VIEW,
      order: "history",
    }),
  ).toEqual([longest, stoppedEarly, oneCandle, waiting]);
});
