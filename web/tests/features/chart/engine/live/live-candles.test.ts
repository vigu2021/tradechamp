import { describe, expect, it } from "vitest";

import type { BinanceCandle } from "@/features/chart/binance";
import {
  type LiveCandles,
  withLiveCandles,
  withNewerVersions,
} from "@/features/chart/engine/live/live-candles";
import { MINUTE_MS } from "@/features/chart/timeframes";
import { candle } from "@/tests/features/chart/builders";

const FIVE = 5 * MINUTE_MS;
const NOON = Date.parse("2026-12-28T12:00Z");
/** Our server has 12:00 up to and including the minute 12:06. */
const SAVED = [candle(NOON, "1"), candle(NOON + FIVE, "2")];
const NEWEST_SAVED_MINUTE = NOON + 6 * MINUTE_MS;

describe("which candle wins", () => {
  it("is the saved one once all its minutes are saved", () => {
    const live = liveWith([binanceCandle(NOON, "9")]);

    expect(closes(live)).toEqual([1, 2]);
  });

  it("is the live one until then, also after it finished", () => {
    const live = liveWith([
      binanceCandle(NOON + FIVE, "3"),
      binanceCandle(NOON + 2 * FIVE, "4"),
    ]);

    expect(closes(live)).toEqual([1, 3, 4]);
  });

  it("is the live one after the connection is lost, while our server knows less", () => {
    const live = liveWith([binanceCandle(NOON + FIVE, "3")], {
      status: "lost",
      knownUntil: NEWEST_SAVED_MINUTE + MINUTE_MS + 1,
    });

    expect(closes(live)).toEqual([1, 3]);
  });

  it("is the saved one after the connection is lost, once our server knows as much", () => {
    const live = liveWith([binanceCandle(NOON + FIVE, "3")], {
      status: "lost",
      knownUntil: NEWEST_SAVED_MINUTE + MINUTE_MS,
    });

    expect(closes(live)).toEqual([1, 2]);
  });
});

it("adds no live candle after a hole", () => {
  const live = liveWith([binanceCandle(NOON + 3 * FIVE, "4")], {
    coveredFrom: NOON + 3 * FIVE,
  });

  expect(closes(live)).toEqual([1, 2]);
});

it("leaves out a finished candle our server says never was", () => {
  const live = liveWith([
    binanceCandle(NOON, "9"),
    binanceCandle(NOON + FIVE, "3"),
  ]);
  const saved = [candle(NOON - FIVE, "0")];

  const candles = withLiveCandles(saved, live, NEWEST_SAVED_MINUTE, "5m");

  expect(candles.map(({ close }) => close)).toEqual([0, 3]);
});

it("keeps the version with the most trades, whichever came last", () => {
  const known = [binanceCandle(NOON, "5", 10)];

  const candles = withNewerVersions(known, [
    binanceCandle(NOON + FIVE, "7", 1),
    binanceCandle(NOON, "4", 9),
    binanceCandle(NOON + FIVE, "8", 2),
  ]);

  expect(candles.map(({ close }) => close)).toEqual([5, 8]);
});

function closes(live: LiveCandles): number[] {
  return withLiveCandles(SAVED, live, NEWEST_SAVED_MINUTE, "5m").map(
    ({ close }) => close,
  );
}

function liveWith(
  candles: BinanceCandle[],
  changes: Partial<LiveCandles> = {},
): LiveCandles {
  return {
    status: "live",
    candles,
    coveredFrom: NOON,
    knownUntil: NOON + 20 * MINUTE_MS,
    ...changes,
  };
}

function binanceCandle(
  openTime: number,
  close: string,
  tradeCount = 1,
): BinanceCandle {
  return { ...candle(openTime, close), tradeCount };
}
