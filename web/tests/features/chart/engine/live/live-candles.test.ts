import { expect, it } from "vitest";

import { withLiveMinutes } from "@/features/chart/engine/live/live-candles";
import { MINUTE_MS } from "@/features/chart/timeframes";
import type { Candle } from "@/features/chart/types";
import { candle } from "@/tests/features/chart/builders";

const NOON = Date.parse("2026-12-28T12:00Z");
const FIVE = 5 * MINUTE_MS;
/** Our server has 12:00 up to and including the minute 12:06. */
const SAVED = [candle(NOON, "1"), candle(NOON + FIVE, "2")];
const LOADED_UNTIL = minuteAt(6);

it("adds the minutes since to the newest saved candle", () => {
  const live = [
    minute(7, { open: "300", high: "400", low: "95", close: "350" }),
    minute(8, { open: "350", high: "360", low: "50.5", close: "60.10" }),
  ];

  const newestCandle = candlesWith(live).at(-1);

  expect(newestCandle).toMatchObject({
    openTime: NOON + FIVE,
    open: 100,
    high: 400,
    low: 50.5,
    close: 60.1,
    volume: 37.5,
    exact: { open: "100", high: "400", low: "50.5", close: "60.10" },
  });
  expect(Date.parse(newestCandle?.exact.open_time ?? "")).toBe(NOON + FIVE);
});

it("keeps the saved candle's high and low when the minutes stay between them", () => {
  const live = [minute(7, { high: "105", low: "95" })];

  expect(candlesWith(live).at(-1)).toMatchObject({
    high: 110,
    low: 90,
    exact: { high: "110", low: "90" },
  });
});

it("starts the next candle with its first minute", () => {
  const live = [7, 8, 9, 10, 11].map((number) =>
    minute(number, { open: String(number), close: String(number) }),
  );

  const candles = candlesWith(live);

  expect(candles.map(({ openTime }) => openTime)).toEqual([
    NOON,
    NOON + FIVE,
    NOON + 2 * FIVE,
  ]);
  expect(candles.at(-1)).toMatchObject({ open: 10, close: 11, volume: 25 });
});

it("leaves every saved minute to the saved candles", () => {
  const live = [5, 6, 7].map((number) => minute(number, { volume: "1" }));

  expect(candlesWith(live).at(-1)?.volume).toBe(13.5);
});

it("stops at the first hole", () => {
  const live = [
    minute(7, { close: "7" }),
    minute(9, { close: "9" }),
    minute(10, { close: "10" }),
  ];

  expect(candlesWith(live).map(({ close }) => close)).toEqual([1, 7]);
});

it("adds nothing when the minute after the saved ones is missing", () => {
  expect(candlesWith([minute(8, {}), minute(9, {})])).toEqual(SAVED);
});

it("never changes the saved candles, so a minute isn't counted twice", () => {
  const live = [minute(7, { volume: "1" })];
  candlesWith(live);

  expect(candlesWith(live).at(-1)?.volume).toBe(13.5);
});

function candlesWith(live: Candle[]): readonly Candle[] {
  return withLiveMinutes(SAVED, live, LOADED_UNTIL, "5m");
}

function minuteAt(number: number): number {
  return NOON + number * MINUTE_MS;
}

function minute(
  number: number,
  changes: Partial<
    Record<"open" | "high" | "low" | "close" | "volume", string>
  >,
): Candle {
  const { exact } = candle(minuteAt(number));
  const changed = { ...exact, ...changes };
  return {
    openTime: minuteAt(number),
    open: Number(changed.open),
    high: Number(changed.high),
    low: Number(changed.low),
    close: Number(changed.close),
    volume: Number(changed.volume),
    exact: changed,
  };
}
