import type { IChartApiBase, ISeriesApi } from "lightweight-charts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { listCandles } from "@/features/chart/api";
import {
  CandleChart,
  type ChartView,
} from "@/features/chart/engine/candle-chart";
import { ChartCanvas } from "@/features/chart/engine/canvas/chart-canvas";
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
const OCTOBER = Date.parse("2025-10-19T00:00Z");

let screen: Screen;
let binance: FakeBinance;
let canvas: ChartCanvas;
let chart: CandleChart;
let newestSaved: number;
let oldestSaved: number;
let missing: [number, number];
let preciseFrom: number;

beforeEach(async () => {
  screen = openScreen();
  binance = new FakeBinance();
  newestSaved = NEWEST;
  missing = [0, 0];
  preciseFrom = 0;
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
        const btcPrice = time < preciseFrom ? "48345" : "48345.26";
        const text = instrumentId === pepe.id ? "0.00000381" : btcPrice;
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
  await zoom("out", 8);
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

it("keeps the new candle width when it is switched before that is drawn", async () => {
  await open({});
  await zoom("in", 10);
  expect(canvas.candleWidth).toBeGreaterThan(12);

  const reset = chart.show(viewOf({ hasNormalZoom: true }));
  await nextMicrotasks();
  const switched = chart.show(viewOf({ timeframe: "4h" }));
  await drawn(Promise.all([reset, switched]));

  expect(canvas.candleWidth).toBeCloseTo(8, 1);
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

it("opens Go to at its date, also when it is resized while loading", async () => {
  const place = NEWEST - (NEWEST % HOUR) - 10 * HOUR;

  const shown = chart.show(
    viewOf({ leftEdgeTime: place, canLeaveSpace: true }),
  );
  await screen.resizeTo(900);
  await drawn(shown);

  expect(chart.firstVisibleTime).toBe(place);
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
    chart.refresh({
      ...roundCoin,
      history: { oldestOpenTime: oldestSaved, newestOpenTime: newestSaved },
    }),
  );

  expect(canvas.width).toBeLessThan(width);
  expect(chart.firstVisibleTime).toBe(place);
  expect(chart.currentLeftEdgeTime).toBe(place);
});

it("keeps the place on a filled screen with the widest candles", async () => {
  const place = NEWEST - 200 * MINUTE_MS;
  await open({ timeframe: "1m", leftEdgeTime: place });
  await zoom("in", 30);

  await open({ timeframe: "1d", leftEdgeTime: place });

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
  it("leave a date alone that was opened while they were loading", async () => {
    await open({ timeframe: "1m" });
    newestSaved = NEWEST + 2000 * MINUTE_MS;
    const history = {
      oldestOpenTime: oldestSaved,
      newestOpenTime: newestSaved,
    };
    const grown = { ...btc, history };
    const blockEnd = Math.ceil(MARCH / (1000 * HOUR)) * 1000 * HOUR;
    vi.mocked(listCandles).mockClear();
    const replaceCandles = vi.spyOn(canvas, "replaceCandles");

    const refreshed = chart.refresh(grown);
    const shown = chart.show(
      viewOf({
        instrument: grown,
        leftEdgeTime: blockEnd - 300 * HOUR,
        canLeaveSpace: true,
      }),
    );
    await nextMicrotasks();
    // The old update would ask for its own part of what is shown now.
    const hourRequests = vi
      .mocked(listCandles)
      .mock.calls.filter(([{ timeframe }]) => timeframe === "1h");
    expect(hourRequests).toHaveLength(1);

    await drawn(Promise.all([refreshed, shown]));
    expect(replaceCandles).toHaveBeenCalledTimes(1);
    expect(chart.firstVisibleTime).toBe(blockEnd - 300 * HOUR);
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

    expect(chart.currentLeftEdgeTime).not.toBeNull();
    expect(drawnCloses().at(-1)).toBe(49319);
  });
});

describe("moved with keys", () => {
  const WIDE = 1200;
  const newestSpace = () =>
    (canvas.visibleRange?.to ?? 0) - drawnCloses().length;

  it("goes a tenth of the screen with each press, also with a few in one frame", async () => {
    await screen.resizeTo(WIDE);
    await open({ timeframe: "1m", leftEdgeTime: MARCH });
    const from = canvas.visibleRange?.from ?? 0;
    const tenth = canvas.width / canvas.candleWidth / 10;

    chart.move(-0.1);
    expect(canvas.visibleRange?.from).toBeCloseTo(from - tenth);

    chart.move(-0.1);
    chart.move(-0.1);
    expect(canvas.visibleRange?.from).toBeCloseTo(from - 3 * tenth);
  });

  it("never jumps while older candles arrive, with frames slower than the presses", async () => {
    await screen.resizeTo(WIDE);
    await open({ timeframe: "1m", leftEdgeTime: MARCH });
    answerAfter(120);
    useFrames(40);
    const stepMs = (canvas.width / canvas.candleWidth / 10) * MINUTE_MS;

    for (let i = 0; i < 300; i++) {
      const before = chart.firstVisibleTime ?? 0;
      chart.move(-0.1);
      await vi.advanceTimersByTimeAsync(33);
      const movedMs = before - (chart.firstVisibleTime ?? 0);
      expect(movedMs).toBeGreaterThanOrEqual(0);
      expect(movedMs).toBeLessThanOrEqual(stepMs + MINUTE_MS);
    }
    await vi.advanceTimersByTimeAsync(2000);

    expect(chart.firstVisibleTime).toBeLessThan(MARCH - 100 * stepMs);
    expect(chart.currentLeftEdgeTime).toBe(chart.firstVisibleTime);
  });

  it.each([
    PHONE_WIDTH,
    WIDE,
  ])("comes back to where it opened with the right arrow, %i wide", async (width) => {
    await screen.resizeTo(width);
    await open({});
    const openingRange = canvas.visibleRange;

    await moveWithKeys(-0.25, 1);
    await moveWithKeys(0.1, 4);

    expect(canvas.visibleRange?.to).toBeCloseTo(openingRange?.to ?? 0);
    expect(chart.currentLeftEdgeTime).toBeNull();
  });

  it("goes back to where the newest candle belongs, also when that is on screen already", async () => {
    await open({});
    const openingRange = canvas.visibleRange;
    chart.move(-0.1);
    await nextFrames();
    expect(chart.getSnapshot().isNewestVisible).toBe(true);
    expect(canvas.visibleRange?.to).not.toBeCloseTo(openingRange?.to ?? 0);

    await drawn(chart.goToNewest());

    expect(canvas.visibleRange?.to).toBeCloseTo(openingRange?.to ?? 0);
  });

  it("keeps the space after the newest candle when zooming", async () => {
    await screen.resizeTo(WIDE);
    await open({});
    const space = newestSpace();

    await zoomWithKeys("in", 8);

    expect(canvas.candleWidth).toBeGreaterThan(12);
    expect(newestSpace()).toBeCloseTo(space, 0);
  });

  it("keeps every candle of a young coin on screen when zooming in", async () => {
    oldestSaved = NEWEST_DAY - 5 * DAY;
    await open({ timeframe: "1d" });

    await zoomWithKeys("in", 12);

    expect(canvas.candleWidth).toBeGreaterThan(20);
    expect(chart.firstVisibleTime).toBe(oldestSaved);
    expect(chart.getSnapshot().isNewestVisible).toBe(true);
  });

  it("leaves a young coin in place, which new candles then don't push off the screen", async () => {
    oldestSaved = NEWEST_DAY - 5 * DAY;
    await open({ timeframe: "1d" });

    chart.move(-0.1);
    await saveUntil(NEWEST + DAY);

    expect(chart.firstVisibleTime).toBe(oldestSaved);
  });

  it("stays where it is while another timeframe loads", async () => {
    await open({ timeframe: "1m", leftEdgeTime: MARCH });
    const range = canvas.visibleRange;

    const shown = chart.show(viewOf({ timeframe: "4h", leftEdgeTime: MARCH }));
    chart.move(-0.1);
    chart.zoom("in");
    expect(canvas.visibleRange).toEqual(range);

    await drawn(shown);
    expect(chart.currentLeftEdgeTime).toBe(MARCH);
  });

  it("leaves the old picture alone when going to the newest while another timeframe loads", async () => {
    await open({ timeframe: "1m" });
    chart.move(-0.1);
    await vi.advanceTimersByTimeAsync(1000);
    const range = canvas.visibleRange;
    expect(chart.currentLeftEdgeTime).toBeNull();

    const shown = chart.show(viewOf({ timeframe: "4h" }));
    const moveTo = vi.spyOn(canvas, "moveTo");
    void chart.goToNewest();

    expect(moveTo).not.toHaveBeenCalled();
    expect(canvas.visibleRange).toEqual(range);
    await drawn(shown);
  });

  it("goes only a tenth to older candles from a date with an empty part after it", async () => {
    await openRecentDate(10);
    const { from, to } = canvas.visibleRange ?? { from: 0, to: 0 };

    chart.move(-0.1);

    expect(from - (canvas.visibleRange?.from ?? 0)).toBeCloseTo(
      (to - from) / 10,
    );
  });

  it("shows older candles when zooming out beside an empty part", async () => {
    await openRecentDate(10);
    const { firstVisibleTime } = chart;
    const space = newestSpace();

    await zoomWithKeys("out", 6);

    expect(chart.firstVisibleTime).toBeLessThan(firstVisibleTime ?? 0);
    expect(newestSpace()).toBeCloseTo(space, 0);
  });

  it.each([
    10, 90, 106, 120, 135,
  ])("keeps the newest candle on screen when zooming in from a date %i candles before it", async (candleCount) => {
    await openRecentDate(candleCount);

    await zoomWithKeys("in", 20);

    expect(chart.getSnapshot().isNewestVisible).toBe(true);
    expect(canvas.candleWidth).toBeGreaterThan(40);
  });

  it("stops at the last loaded candle on either side while more are on their way", async () => {
    await openWithOneBlock(WIDE);

    await moveWithKeys(0.1, 80);
    expect(canvas.visibleRange?.to).toBeCloseTo(drawnCloses().length - 0.5);

    await moveWithKeys(-0.1, 80);
    expect(canvas.visibleRange?.from).toBeCloseTo(-0.5);
  });

  it.each([
    0.1, -0.1,
  ])("keeps the remembered place when every loaded candle is on screen and a key held until more arrive moves by %d", async (screenShare) => {
    await openWithOneBlock(2560);
    await zoomWithKeys("out", 20);
    const leftEdgeTime = chart.currentLeftEdgeTime;
    expect(leftEdgeTime).not.toBeNull();

    while (drawnCloses().length === 1000) {
      chart.move(screenShare);
      await vi.advanceTimersByTimeAsync(33);
    }
    await vi.advanceTimersByTimeAsync(SLOW_ANSWER_MS);

    expect(drawnCloses().length).toBeGreaterThan(1000);
    expect(chart.currentLeftEdgeTime).toBe(leftEdgeTime);
  });

  describe.each([
    { width: 2560, timeframe: "1m", leftEdgeTime: MARCH },
    { width: 430, timeframe: "1d", leftEdgeTime: OCTOBER },
  ] as const)("with every loaded $timeframe candle on a screen $width wide, when older ones arrive first", ({
    width,
    timeframe,
    leftEdgeTime,
  }) => {
    beforeEach(async () => {
      await screen.resizeTo(width);
      const shown = chart.show(viewOf({ timeframe, leftEdgeTime }));
      await nextMicrotasks();
      answerAfter(SLOW_ANSWER_MS, {
        newerThan: leftEdgeTime,
        newerMs: SLOW_ANSWER_MS * 2,
      });
      await drawn(shown);
      await zoomWithKeys("out", 28);
      await vi.advanceTimersByTimeAsync(1000);
    });

    it("stays in place", async () => {
      const { firstVisibleTime } = chart;

      await olderCandlesArrive();
      expect(chart.firstVisibleTime).toBe(firstVisibleTime);
      await nextFrames();
      expect(chart.firstVisibleTime).toBe(firstVisibleTime);

      await vi.advanceTimersByTimeAsync(SLOW_ANSWER_MS * 2);
      expect(chart.firstVisibleTime).toBe(firstVisibleTime);
    });

    it.each([
      0, 20, 60, 1000,
    ])("moves one step with a key pressed %i ms later, and stays there", async (delayMs) => {
      const placeBefore = chart.firstVisibleTime ?? 0;
      const { lengthMs } = TIMEFRAME_RULES[timeframe];
      const stepMs = (canvas.width / canvas.candleWidth / 10) * lengthMs;

      await olderCandlesArrive();
      await vi.advanceTimersByTimeAsync(delayMs);
      chart.move(-0.1);
      expectOneStep(chart.firstVisibleTime);
      await nextFrames();
      expectOneStep(chart.firstVisibleTime);

      await vi.advanceTimersByTimeAsync(SLOW_ANSWER_MS * 2);
      expectOneStep(chart.firstVisibleTime);
      expectOneStep(chart.currentLeftEdgeTime);

      function expectOneStep(placeNow: number | null): void {
        const movedMs = placeBefore - (placeNow ?? 0);
        expect(Math.abs(movedMs - stepMs)).toBeLessThanOrEqual(2 * lengthMs);
      }
    });

    async function olderCandlesArrive(): Promise<void> {
      const candleCount = drawnCloses().length;
      while (drawnCloses().length === candleCount) {
        await vi.advanceTimersByTimeAsync(4);
      }
    }
  });

  it("still listens after resting where the library can't show what was asked", async () => {
    await screen.resizeTo(WIDE);
    await open({
      timeframe: "1d",
      leftEdgeTime: NEWEST_DAY,
      canLeaveSpace: true,
    });
    await vi.advanceTimersByTimeAsync(1000);
    const { candleWidth } = canvas;

    await zoomWithKeys("in", 1);
    expect(canvas.candleWidth).toBeCloseTo(candleWidth * 1.1);

    await vi.advanceTimersByTimeAsync(1000);
    await zoomWithKeys("in", 1);
    expect(canvas.candleWidth).toBeCloseTo(candleWidth * 1.1 * 1.1);
  });

  it("changes the zoom by a tenth with each press", async () => {
    await open({ timeframe: "1m", leftEdgeTime: MARCH });
    const { candleWidth } = canvas;

    await zoomWithKeys("in", 1);
    expect(canvas.candleWidth).toBeCloseTo(candleWidth * 1.1);

    await zoomWithKeys("out", 1);
    expect(canvas.candleWidth).toBeCloseTo(candleWidth * 1.1 * 0.9);
  });

  it.each([
    "pointerup",
    "pointercancel",
  ])("does nothing during a drag, which would throw the chart far away, until %s", async (endOfDrag) => {
    await open({ timeframe: "1m", leftEdgeTime: MARCH });
    const range = canvas.visibleRange;

    screen.container.dispatchEvent(new PointerEvent("pointerdown"));
    chart.move(-0.1);
    chart.zoom("in");
    expect(canvas.visibleRange).toEqual(range);

    window.dispatchEvent(new PointerEvent(endOfDrag));
    chart.move(-0.1);
    expect(canvas.visibleRange?.from).toBeLessThan(range?.from ?? 0);
  });

  const SLOW_ANSWER_MS = 20_000;

  /** The blocks on either side are still loading. */
  async function openWithOneBlock(width: number): Promise<void> {
    await screen.resizeTo(width);
    const shown = chart.show(viewOf({ timeframe: "1m", leftEdgeTime: MARCH }));
    await nextMicrotasks();
    answerAfter(SLOW_ANSWER_MS);
    await drawn(shown);
  }

  async function moveWithKeys(
    screenShare: number,
    times: number,
  ): Promise<void> {
    for (let i = 0; i < times; i++) {
      chart.move(screenShare);
      await nextFrames();
    }
  }

  async function openRecentDate(candlesBeforeNewest: number): Promise<void> {
    await screen.resizeTo(WIDE);
    const leftEdgeTime = NEWEST - (NEWEST % HOUR) - candlesBeforeNewest * HOUR;
    await open({ leftEdgeTime, canLeaveSpace: true });
  }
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
  useFrames(200);
}

function useFrames(milliseconds: number): void {
  vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) =>
    Number(setTimeout(() => callback(performance.now()), milliseconds)),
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

/** With the mouse wheel, in the middle of the chart. */
async function zoom(direction: "in" | "out", times: number): Promise<void> {
  const deltaY = direction === "in" ? -100 : 100;
  for (let i = 0; i < times; i++) {
    screen.container.firstElementChild?.dispatchEvent(
      new WheelEvent("wheel", { deltaY, clientX: 200, bubbles: true }),
    );
    await nextFrames();
  }
}

async function zoomWithKeys(
  direction: "in" | "out",
  times: number,
): Promise<void> {
  for (let i = 0; i < times; i++) {
    chart.zoom(direction);
    await nextFrames();
  }
}

/** From now on, candles take this long to load. Those after `newerThan` can take longer. */
function answerAfter(
  milliseconds: number,
  { newerThan = Infinity, newerMs = milliseconds } = {},
): void {
  const answerAtOnce = vi.mocked(listCandles).getMockImplementation();
  vi.mocked(listCandles).mockImplementation(async (query, signal) => {
    const waitMs = query.until > newerThan ? newerMs : milliseconds;
    await new Promise((resolve) => setTimeout(resolve, waitMs));
    return (await answerAtOnce?.(query, signal)) ?? [];
  });
}

async function saveUntil(newestOpenTime: number): Promise<void> {
  newestSaved = newestOpenTime;
  const grown: Instrument = {
    ...btc,
    history: { oldestOpenTime: oldestSaved, newestOpenTime },
  };
  const refreshed = chart.refresh(grown);
  await drawn(refreshed);
}
