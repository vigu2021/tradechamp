import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listCandles } from "@/features/market-data/api";
import {
  CandleChart,
  type ChartView,
} from "@/features/market-data/chart/candle-chart";
import { ChartCanvas } from "@/features/market-data/chart/chart-canvas";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/market-data/timeframes";
import type { Instrument } from "@/features/market-data/types";
import { makeQueryClient } from "@/lib/query-client";
import {
  candle,
  instrument,
  openTimes,
} from "@/tests/features/market-data/builders";
import {
  closeScreen,
  nextFrames,
  openScreen,
  type Screen,
} from "@/tests/features/market-data/real-screen";

vi.mock("@/features/market-data/api");

/** The library sometimes puts the chart somewhere else than it was told to. That is never a move by hand. */
const DAY = 1440 * MINUTE_MS;
const PHONE_WIDTH = 390;
const btc = instrument();
const pepe = instrument({ id: 2, lastPrice: "0.00000381" });
const NEWEST = btc.history?.newestOpenTime ?? 0;
const NEWEST_DAY = NEWEST - (NEWEST % DAY);
const MARCH = Date.parse("2025-03-10T07:35Z");

let screen: Screen;
let canvas: ChartCanvas;
let chart: CandleChart;
let newestSaved: number;
let oldestSaved: number;
let missing: [number, number];

beforeEach(async () => {
  screen = openScreen();
  newestSaved = NEWEST;
  missing = [0, 0];
  oldestSaved = btc.history?.oldestOpenTime ?? 0;
  vi.mocked(listCandles).mockImplementation(
    async ({ instrumentId, timeframe, until, count }) => {
      const { lengthMs } = TIMEFRAME_RULES[timeframe];
      const start = Math.max(until - count * lengthMs, oldestSaved);
      const end = Math.min(until, newestSaved + MINUTE_MS);
      const price = instrumentId === pepe.id ? 0.00000381 : 48345.26;
      const times = openTimes(timeframe, start, end).filter(
        (time) => time < missing[0] || time >= missing[1],
      );
      return times.map((time) => {
        const text = instrumentId === pepe.id ? "0.00000381" : "48345.26";
        return {
          ...candle(time, text),
          open: price,
          high: price * 1.01,
          low: price * 0.99,
        };
      });
    },
  );
  chart = new CandleChart((events) => {
    canvas = new ChartCanvas(screen.container, events);
    return canvas;
  }, makeQueryClient());
  await screen.resizeTo(PHONE_WIDTH);
});

afterEach(() => {
  chart.destroy();
  closeScreen(screen);
});

it("keeps the time and the candle width when the price axis gets wider", async () => {
  await open({ timeframe: "1m", leftEdgeTime: MARCH });
  await press("-", 8);
  const place = chart.currentLeftEdgeTime;
  const { width, candleWidth } = canvas;

  await open({ instrument: pepe, timeframe: "1m", leftEdgeTime: place });
  expect(canvas.width).toBeLessThan(width);
  expect(chart.firstVisibleTime).toBe(place);
  expect(canvas.candleWidth).toBeCloseTo(candleWidth, 1);

  await open({ timeframe: "1m", leftEdgeTime: chart.currentLeftEdgeTime });
  expect(chart.firstVisibleTime).toBe(place);
  expect(canvas.width).toBe(width);
  expect(canvas.candleWidth).toBeCloseTo(candleWidth, 1);
});

it("keeps the candle width when the chart is resized while it loads", async () => {
  await open({ leftEdgeTime: MARCH });
  const { candleWidth } = canvas;

  const shown = chart.show(viewOf({ timeframe: "4h", leftEdgeTime: MARCH }));
  await screen.resizeTo(900);
  await shown;
  await nextFrames();

  expect(canvas.candleWidth).toBeCloseTo(candleWidth, 1);
  expect(chart.currentLeftEdgeTime).toBe(MARCH);
});

it("keeps the place on a filled screen with the widest candles", async () => {
  const place = NEWEST - 200 * MINUTE_MS;
  await open({ timeframe: "1m", leftEdgeTime: place });

  await open({ timeframe: "1d", leftEdgeTime: place });
  await press("+", 12);

  expect(canvas.candleWidth).toBeCloseTo(60, 0);
  expect(chart.getSnapshot().isNewestVisible).toBe(true);
  expect(chart.currentLeftEdgeTime).toBe(place);
});

it("opens at the normal width after a gap that ends just before a block does", async () => {
  const blockMs = 1000 * MINUTE_MS;
  const nextCandle = Math.ceil(MARCH / blockMs) * blockMs - 10 * MINUTE_MS;
  missing = [MARCH - DAY, nextCandle];

  await open({ timeframe: "1m", leftEdgeTime: MARCH });

  expect(canvas.candleWidth).toBeCloseTo(8, 1);
  expect(chart.firstVisibleTime).toBe(nextCandle);
  expect(chart.currentLeftEdgeTime).toBe(MARCH);
});

describe("new candles", () => {
  it("leave a period alone that was opened while they were loading", async () => {
    await open({ timeframe: "1m" });
    newestSaved = NEWEST + 2000 * MINUTE_MS;
    const history = {
      oldestOpenTime: oldestSaved,
      newestOpenTime: newestSaved,
    };
    const grown = { ...btc, history };

    const refreshed = chart.refresh(grown);
    const shown = chart.show(
      viewOf({
        instrument: grown,
        leftEdgeTime: MARCH,
        rightEdgeTime: MARCH + DAY,
        canLeaveSpace: true,
      }),
    );
    await nextFrames();
    await Promise.all([refreshed, shown]);
    await nextFrames();

    expect(canvas.width / canvas.candleWidth).toBeCloseTo(24, 0);
  });

  it("fill the screen of a young coin before the oldest ones leave it", async () => {
    oldestSaved = NEWEST_DAY - 5 * DAY;
    const place = NEWEST_DAY - DAY;
    await open({ timeframe: "1d", leftEdgeTime: place });
    expect(chart.firstVisibleTime).toBe(oldestSaved);

    for (let day = 1; day <= 10; day++) {
      await saveUntil(NEWEST + day * DAY);
      expect(chart.firstVisibleTime).toBe(oldestSaved);
    }
    expect(chart.currentLeftEdgeTime).toBe(place);

    await saveUntil(NEWEST + 60 * DAY);
    expect(chart.firstVisibleTime).toBeGreaterThan(oldestSaved);
    expect(chart.getSnapshot().isNewestVisible).toBe(true);
    expect(chart.currentLeftEdgeTime).toBe(place);
  });

  it("leave the date from Go to alone, even if it is the newest candle", async () => {
    await open({
      timeframe: "1d",
      leftEdgeTime: NEWEST_DAY,
      canLeaveSpace: true,
    });
    // The library always shows two candles.
    expect(chart.firstVisibleTime).toBe(NEWEST_DAY - DAY);
    expect(chart.currentLeftEdgeTime).toBe(NEWEST_DAY);

    await saveUntil(NEWEST + DAY);

    expect(chart.firstVisibleTime).toBe(NEWEST_DAY);
    expect(chart.currentLeftEdgeTime).toBe(NEWEST_DAY);
  });
});

function viewOf(changes: Partial<ChartView>): ChartView {
  return { instrument: btc, timeframe: "1h", leftEdgeTime: null, ...changes };
}

async function open(changes: Partial<ChartView>): Promise<void> {
  const shown = chart.show(viewOf(changes));
  await nextFrames();
  await shown;
  await nextFrames();
}

async function press(key: string, times: number): Promise<void> {
  for (let i = 0; i < times; i++) {
    chart.handleKey(key);
    await nextFrames();
  }
}

async function saveUntil(newestOpenTime: number): Promise<void> {
  newestSaved = newestOpenTime;
  const grown: Instrument = {
    ...btc,
    history: { oldestOpenTime: oldestSaved, newestOpenTime },
  };
  const refreshed = chart.refresh(grown);
  await nextFrames();
  await refreshed;
  await nextFrames();
}
