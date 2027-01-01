import type { IChartApiBase, ISeriesApi } from "lightweight-charts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listCandles } from "@/features/chart/api";
import {
  CandleChart,
  type ChartView,
} from "@/features/chart/engine/candle-chart";
import { ChartCanvas } from "@/features/chart/engine/canvas/chart-canvas";
import { goToPeriod } from "@/features/chart/go-to-period";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Instrument } from "@/features/chart/types";
import { makeQueryClient } from "@/lib/query-client";
import { candle, openTimes } from "@/tests/features/chart/builders";
import {
  candlesAnswer,
  FakeBinance,
} from "@/tests/features/chart/fake-binance";
import {
  closeScreen,
  nextFrames,
  openScreen,
  type Screen,
} from "@/tests/features/chart/real-screen";
import { instrument } from "@/tests/support/coins";

vi.mock("@/features/chart/api");

/** The library sometimes puts the chart somewhere else than it was told to. That is never a move by hand. */
const HOUR = 60 * MINUTE_MS;
const DAY = 24 * HOUR;
const PHONE_WIDTH = 390;
const btc = instrument();
const pepe = instrument({ id: 2, lastPrice: "0.00000381" });
const NEWEST = btc.history?.newestOpenTime ?? 0;
const NEWEST_DAY = NEWEST - (NEWEST % DAY);
const MARCH = Date.parse("2025-03-10T07:35Z");

let screen: Screen;
let binance: FakeBinance;
let canvas: ChartCanvas;
let chart: CandleChart;
let newestSaved: number;
let oldestSaved: number;
let missing: [number, number];
let preciseFrom: number;
let expensiveFrom: number;

beforeEach(async () => {
  screen = openScreen();
  binance = new FakeBinance();
  newestSaved = NEWEST;
  missing = [0, 0];
  preciseFrom = 0;
  expensiveFrom = Number.POSITIVE_INFINITY;
  oldestSaved = btc.history?.oldestOpenTime ?? 0;
  vi.mocked(listCandles).mockImplementation(
    async ({ instrumentId, timeframe, until, count }) => {
      const { lengthMs } = TIMEFRAME_RULES[timeframe];
      const start = Math.max(until - count * lengthMs, oldestSaved);
      const end = Math.min(until, newestSaved + MINUTE_MS);
      const usualPrice = instrumentId === pepe.id ? 0.00000381 : 48345.26;
      const times = openTimes(timeframe, start, end).filter(
        (time) => time < missing[0] || time >= missing[1],
      );
      return times.map((time) => {
        const btcPrice = time < preciseFrom ? "48345" : "48345.26";
        const text = instrumentId === pepe.id ? "0.00000381" : btcPrice;
        const price = time < expensiveFrom ? usualPrice : usualPrice * 100;
        return {
          ...candle(time, text),
          close: price,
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
  await drawn(shown);

  expect(canvas.candleWidth).toBeCloseTo(candleWidth, 1);
  expect(chart.currentLeftEdgeTime).toBe(MARCH);
});

it("shows everything asked for when it is resized while a block's last candles load", async () => {
  const place =
    Math.ceil(MARCH / (1000 * MINUTE_MS)) * 1000 * MINUTE_MS - 50 * MINUTE_MS;

  const shown = chart.show(viewOf({ timeframe: "1m", leftEdgeTime: place }));
  await screen.resizeTo(900);
  await drawn(shown);

  expect(chart.firstVisibleTime).toBe(place);
  expect(canvas.candleWidth).toBeCloseTo(8, 1);
});

it("is ready only when it has the width it keeps", async () => {
  const widths: number[] = [];
  chart.subscribe(() => {
    if (chart.getSnapshot().status === "ready") {
      widths.push(canvas.candleWidth);
    }
  });

  await open({ instrument: pepe, timeframe: "1m", leftEdgeTime: MARCH });

  expect(widths[0]).toBeCloseTo(8, 1);
});

it.each([
  1, 2, 3, 4, 5, 6,
])("remembers a scroll %i frames after opening", async (frames) => {
  const shown = chart.show(viewOf({ timeframe: "1m", leftEdgeTime: MARCH }));
  for (let i = 0; i < frames; i++) {
    await vi.advanceTimersByTimeAsync(16);
  }
  scrollSideways();
  await drawn(shown);

  expect(chart.currentLeftEdgeTime).toBe(chart.firstVisibleTime);
});

it("never pulls a scroll back when the frames are slow", async () => {
  await open({ timeframe: "1m", leftEdgeTime: MARCH });
  useSlowFrames();

  for (let i = 0; i < 6; i++) {
    const before = chart.firstVisibleTime ?? 0;
    scrollSideways();
    await vi.advanceTimersByTimeAsync(470);
    expect(chart.firstVisibleTime).toBeLessThan(before);
  }
  await vi.advanceTimersByTimeAsync(2000);

  expect(chart.currentLeftEdgeTime).toBe(chart.firstVisibleTime);
});

it("keeps the place after a turn of the wheel that moved nothing", async () => {
  preciseFrom = NEWEST + MINUTE_MS;
  const place = NEWEST - 200 * MINUTE_MS;
  const roundCoin = { ...btc, lastPrice: "48345" };
  await open({ instrument: roundCoin, timeframe: "1m", leftEdgeTime: place });
  // Until it rests, opening it would hide what the wheel does.
  await vi.advanceTimersByTimeAsync(1000);
  const { width } = canvas;
  screen.container.firstElementChild?.dispatchEvent(
    new WheelEvent("wheel", { clientX: 200, bubbles: true }),
  );
  await vi.advanceTimersByTimeAsync(1000);

  newestSaved = NEWEST + MINUTE_MS;
  await drawn(
    chart.refresh(
      {
        ...roundCoin,
        history: { oldestOpenTime: oldestSaved, newestOpenTime: newestSaved },
      },
      false,
    ),
  );

  expect(canvas.width).toBeLessThan(width);
  expect(chart.firstVisibleTime).toBe(place);
  expect(chart.currentLeftEdgeTime).toBe(place);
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

it("steps once for every arrow key, also faster than the screen is drawn", async () => {
  await open({ leftEdgeTime: MARCH });
  await press("PageUp", 1);
  const lastOnScreen = chart.getSnapshot().candleToRead?.openTime ?? 0;

  for (let i = 0; i < 3; i++) {
    chart.handleKey("ArrowRight");
  }
  await drawn(nextMicrotasks());

  expect(chart.getSnapshot().candleToRead?.openTime).toBe(
    lastOnScreen + 3 * HOUR,
  );
});

it("steps from the last candle to the next one with the mouse on the chart", async () => {
  await open({ leftEdgeTime: MARCH });
  const lastOnScreen = chart.getSnapshot().candleToRead?.openTime ?? 0;
  pointAtRightEdge();
  await nextFrames();
  expect(chart.getSnapshot().candleToRead?.openTime).toBe(lastOnScreen);

  await press("ArrowRight", 1);
  await press("-", 1);

  expect(chart.getSnapshot().candleToRead?.openTime).toBe(lastOnScreen + HOUR);
});

it("shows the whole period from Go to when its prices make the axis wider", async () => {
  expensiveFrom = Date.parse("2025-07-01T00:00Z");
  await open({ timeframe: "4h", leftEdgeTime: Date.parse("2024-03-10") });
  const { width } = canvas;
  const lastDay = new Date(Date.parse("2025-07-01") + (width / 12 - 1) * DAY);
  const days = {
    fromDay: "2025-07-01",
    toDay: lastDay.toISOString().slice(0, 10),
  };

  const period = goToPeriod(days, "4h", width);
  await open({ ...period, canLeaveSpace: true });

  expect(canvas.width).toBeLessThan(width);
  const lastOnScreen = chart.getSnapshot().candleToRead?.openTime ?? 0;
  const { lengthMs } = TIMEFRAME_RULES[period?.timeframe ?? "4h"];
  expect(lastOnScreen + lengthMs).toBeGreaterThanOrEqual(
    period?.rightEdgeTime ?? Infinity,
  );
});

it("leaves room for the values again when only the height changes", async () => {
  await screen.resizeTo(PHONE_WIDTH, 900);
  await open({ leftEdgeTime: MARCH });
  const marginBefore = topMargin();

  await screen.resizeTo(PHONE_WIDTH, 600);

  expect(topMargin()).toBeGreaterThan(marginBefore);
});

it("keeps the left edge however often the window is resized", async () => {
  await open({ leftEdgeTime: MARCH });
  const { firstVisibleTime } = chart;

  for (const width of [800, 500, 900, 450, 1000, 600]) {
    await drawn(screen.resizeTo(width));

    expect(chart.firstVisibleTime).toBe(firstVisibleTime);
  }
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
    const blockEnd = Math.ceil(MARCH / (1000 * HOUR)) * 1000 * HOUR;
    vi.mocked(listCandles).mockClear();

    const refreshed = chart.refresh(grown, false);
    const shown = chart.show(
      viewOf({
        instrument: grown,
        leftEdgeTime: blockEnd - 30 * HOUR,
        rightEdgeTime: blockEnd - 6 * HOUR,
        canLeaveSpace: true,
      }),
    );
    await nextMicrotasks();
    // The old update would ask for its own part of the new period.
    const hourRequests = vi
      .mocked(listCandles)
      .mock.calls.filter(([{ timeframe }]) => timeframe === "1h");
    expect(hourRequests).toHaveLength(1);

    await drawn(Promise.all([refreshed, shown]));
    expect(canvas.width / canvas.candleWidth).toBeCloseTo(24, 0);
    expect(chart.firstVisibleTime).toBe(blockEnd - 30 * HOUR);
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

  it("leave the place alone when their prices make the axis wider", async () => {
    preciseFrom = NEWEST + MINUTE_MS;
    const place = NEWEST - 200 * MINUTE_MS;
    const roundCoin = { ...btc, lastPrice: "48345" };
    await open({
      instrument: roundCoin,
      timeframe: "1m",
      leftEdgeTime: place,
    });
    const { width } = canvas;

    await saveUntil(NEWEST + MINUTE_MS);

    expect(canvas.width).toBeLessThan(width);
    expect(chart.firstVisibleTime).toBe(place);
    expect(chart.currentLeftEdgeTime).toBe(place);
  });

  it("leave a Go to date alone that starts a block", async () => {
    const blockStart = Math.floor(NEWEST / (300 * DAY)) * 300 * DAY;
    newestSaved = blockStart + HOUR;
    const youngest = {
      ...btc,
      history: { oldestOpenTime: oldestSaved, newestOpenTime: newestSaved },
    };
    await open({
      instrument: youngest,
      timeframe: "1d",
      leftEdgeTime: blockStart,
      canLeaveSpace: true,
    });
    expect(chart.currentLeftEdgeTime).toBe(blockStart);

    for (const day of [1, 2]) {
      await saveUntil(blockStart + day * DAY + HOUR);
      expect(chart.firstVisibleTime).toBe(blockStart);
      expect(chart.currentLeftEdgeTime).toBe(blockStart);
    }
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

describe("live candles", () => {
  const openLive = async () => {
    binance.isUp = true;
    binance.answerCandles = async () =>
      candlesAnswer(
        [0, 1, 2].map((i) => candle(NEWEST + i * MINUTE_MS, `4920${i}`)),
      );
    await open({ timeframe: "1m" });
  };

  it("give way to a saved one that isn't the newest", async () => {
    await openLive();
    const from = canvas.visibleRange?.from;
    expect(drawnCloses().slice(-3)).toEqual([48345.26, 49201, 49202]);

    await saveUntil(NEWEST + MINUTE_MS);

    expect(drawnCloses().slice(-3)).toEqual([48345.26, 48345.26, 49202]);
    expect(canvas.visibleRange?.from).toBeCloseTo(from ?? 0);
  });

  it("go on with the next one, and the chart follows", async () => {
    await openLive();
    const from = canvas.visibleRange?.from ?? 0;

    binance.socket.sendCandle(candle(NEWEST + 2 * MINUTE_MS, "49300"), 2);
    binance.socket.sendCandle(candle(NEWEST + 3 * MINUTE_MS, "49301"), 1);
    await nextFrames();

    expect(drawnCloses().slice(-3)).toEqual([49201, 49300, 49301]);
    expect(canvas.visibleRange?.from).toBeCloseTo(from + 1);
  });

  it("let a scroll finish on a slow phone while prices tick", async () => {
    await openLive();
    useSlowFrames();
    scrollSideways();

    for (let i = 0; i < 20; i++) {
      binance.socket.sendCandle(
        candle(NEWEST + 2 * MINUTE_MS, String(49300 + i)),
        2 + i,
      );
      await vi.advanceTimersByTimeAsync(100);
    }

    expect(chart.getSnapshot().restingLeftEdgeTime).not.toBeNull();
    expect(drawnCloses().at(-1)).toBe(49319);
  });
});

function viewOf(changes: Partial<ChartView>): ChartView {
  return { instrument: btc, timeframe: "1h", leftEdgeTime: null, ...changes };
}

/** What the library really holds. */
function drawnCloses(): number[] {
  const series: ISeriesApi<"Candlestick"> = Reflect.get(canvas, "candleSeries");
  return series.data().map((bar) => ("close" in bar ? bar.close : 0));
}

async function open(changes: Partial<ChartView>): Promise<void> {
  await drawn(chart.show(viewOf(changes)));
}

/** Correcting the place can take a few frames more than drawing it. */
async function drawn(change: Promise<unknown>): Promise<void> {
  for (let i = 0; i < 4; i++) {
    await nextFrames();
  }
  await change;
}

async function nextMicrotasks(): Promise<void> {
  await vi.advanceTimersByTimeAsync(0);
}

/** Longer apart than the chart waits before it takes itself to stand still. */
function useSlowFrames(): void {
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) =>
    Number(setTimeout(() => callback(performance.now()), 200)),
  );
  vi.spyOn(window, "cancelAnimationFrame").mockImplementation((id) =>
    clearTimeout(id),
  );
}

function scrollSideways(): void {
  screen.container.firstElementChild?.dispatchEvent(
    new WheelEvent("wheel", { deltaX: -200, clientX: 200, bubbles: true }),
  );
}

/** The part of the height that stays free above the candles. */
function topMargin(): number {
  const library: IChartApiBase = Reflect.get(canvas, "chart");
  const { scaleMargins } = library.priceScale("right").options();
  return scaleMargins.top;
}

function pointAtRightEdge(): void {
  const place = { clientX: canvas.width - 2, clientY: 200, bubbles: true };
  for (const part of screen.container.querySelectorAll("canvas")) {
    part.dispatchEvent(new MouseEvent("mouseenter", place));
    part.dispatchEvent(new MouseEvent("mousemove", place));
  }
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
  const refreshed = chart.refresh(grown, false);
  await drawn(refreshed);
}
