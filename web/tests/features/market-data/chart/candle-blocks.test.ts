import { describe, expect, it } from "vitest";

import {
  blockEnd,
  blockHolding,
  blocksBetween,
  isBlockFinished,
  keepBlocks,
  reachesNewest,
  withNewestCandles,
} from "@/features/market-data/chart/candle-blocks";
import {
  MINUTE_MS,
  TIMEFRAME_RULES,
  TIMEFRAMES,
} from "@/features/market-data/timeframes";
import { candle } from "@/tests/features/market-data/builders";

const HOUR = 60 * MINUTE_MS;
const oldestOpenTime = Date.parse("2022-01-01T00:00Z");
const newestOpenTime = Date.parse("2026-12-28T06:17Z");
const history = { oldestOpenTime, newestOpenTime };

describe.each(TIMEFRAMES)("the blocks of %s", (timeframe) => {
  const { lengthMs, candlesPerBlock } = TIMEFRAME_RULES[timeframe];

  it("start where the one before ends", () => {
    const block = blockHolding(oldestOpenTime, timeframe);
    const end = blockEnd(block, timeframe);

    expect(blockHolding(end - 1, timeframe)).toBe(block);
    expect(blockHolding(end, timeframe)).toBe(block + 1);
    expect(end - blockEnd(block - 1, timeframe)).toBe(
      lengthMs * candlesPerBlock,
    );
  });

  it("stop at both ends of the history", () => {
    const everything = blocksBetween(0, newestOpenTime * 2, timeframe, history);

    expect(everything).toEqual({
      first: blockHolding(oldestOpenTime, timeframe),
      last: blockHolding(newestOpenTime, timeframe),
    });
  });

  it("are finished once their last minute is saved", () => {
    const lastMinute = blockEnd(5, timeframe) - MINUTE_MS;

    expect(isBlockFinished(5, timeframe, lastMinute - MINUTE_MS)).toBe(false);
    expect(isBlockFinished(5, timeframe, lastMinute)).toBe(true);
  });
});

describe("keepBlocks", () => {
  const run = {
    firstBlock: 10,
    blocks: [[candle(1)], [candle(2)], [], [candle(4)]],
    loadedUntil: 0,
  };

  it("keeps the blocks inside the range", () => {
    expect(keepBlocks(run, { first: 11, last: 12 })).toEqual({
      firstBlock: 11,
      blocks: [[candle(2)], []],
      loadedUntil: 0,
    });
  });

  it("keeps everything when the range is wider", () => {
    expect(keepBlocks(run, { first: 1, last: 99 })).toEqual(run);
  });
});

describe("withNewestCandles", () => {
  const secondLastHour = blockEnd(0, "1h") - 2 * HOUR;
  const lastHour = blockEnd(0, "1h") - HOUR;
  const run = {
    firstBlock: 0,
    blocks: [[candle(secondLastHour), candle(lastHour, "1")]],
    loadedUntil: lastHour,
  };

  it("replaces the candle that grew and starts the next block", () => {
    const newRun = withNewestCandles(
      run,
      [candle(lastHour, "2"), candle(lastHour + HOUR)],
      "1h",
      lastHour + HOUR,
    );

    expect(newRun.blocks).toEqual([
      [candle(secondLastHour), candle(lastHour, "2")],
      [candle(lastHour + HOUR)],
    ]);
    expect(reachesNewest(newRun, "1h")).toBe(true);
  });

  it("changes nothing when there are none", () => {
    expect(withNewestCandles(run, [], "1h", lastHour)).toEqual(run);
  });
});
