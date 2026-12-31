import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type CandlesRequest, listCandles } from "@/features/chart/api";
import {
  CandleChart,
  type ChartView,
  EMPTY_SNAPSHOT,
} from "@/features/chart/engine/candle-chart";
import {
  MINUTE_MS,
  TIMEFRAME_RULES,
  TIMEFRAMES,
} from "@/features/chart/timeframes";
import type { Candle, Instrument } from "@/features/chart/types";
import { makeQueryClient } from "@/lib/query-client";
import { candle, openTimes } from "@/tests/features/chart/builders";
import {
  candlesAnswer,
  FakeBinance,
} from "@/tests/features/chart/fake-binance";
import { FakeCanvas } from "@/tests/features/chart/fake-canvas";
import { apiError } from "@/tests/support/api-error";
import { instrument } from "@/tests/support/coins";

vi.mock("@/features/chart/api");

const HOUR = 60 * MINUTE_MS;
const DAY = 24 * HOUR;
const REST_MS = 200;
const btc = instrument();
const newCoin = instrument({ id: 2, history: null, lastPrice: null });
const pepe = instrument({ id: 3, lastPrice: "0.00000381" });
const NEWEST = btc.history?.newestOpenTime ?? 0;
const OLDEST = btc.history?.oldestOpenTime ?? 0;
/** The blocks 1m candles are loaded in. */
const BLOCK_MS = 1000 * MINUTE_MS;
const AUGUST = Date.parse("2024-08-05T07:00Z");

/** What the API has saved. Tests change it. */
let saved: { newestOpenTime: number; missing: [number, number] };
let requests: CandlesRequest[];
let binance: FakeBinance;
let tradeCount: number;
let canvas: FakeCanvas;
let chart: CandleChart;

beforeEach(() => {
  vi.useFakeTimers();
  saved = { newestOpenTime: NEWEST, missing: [0, 0] };
  requests = [];
  binance = new FakeBinance();
  tradeCount = 1;
  answerWith(async (request) => savedCandles(request));
  chart = new CandleChart((events) => {
    canvas = new FakeCanvas(events);
    return canvas;
  }, makeQueryClient());
});

afterEach(() => {
  chart.destroy();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("opening", () => {
  it("shows the newest candle, and loads only what the screen needs first", async () => {
    const answers = holdAnswers();
    void chart.show(viewOf());
    await settle();
    expect(requests).toHaveLength(1);

    answers.release("1h");
    await settle();
    expect(canvas.edges.right).toBe(hourOf(NEWEST));
    expect(chart.getSnapshot()).toMatchObject({
      status: "ready",
      isNewestVisible: true,
      priceDecimals: 2,
    });
  });

  it("puts the asked time at the left edge", async () => {
    await open({ leftEdgeTime: AUGUST });

    expect(canvas.edges.left).toBe(AUGUST);
    expect(chart.getSnapshot().isNewestVisible).toBe(false);
  });

  it("fits the asked period on the screen", async () => {
    await open({ leftEdgeTime: AUGUST, rightEdgeTime: AUGUST + 5 * DAY });

    expect(canvas.edges.left).toBe(AUGUST);
    expect(canvas.edges.right).toBe(AUGUST + 5 * DAY - HOUR);
  });

  it.each([
    ["4h in Bangkok", "4h", "2024-08-04T17:00Z", "2024-08-08T17:00Z"],
    ["1h in Kolkata", "1h", "2024-08-04T18:30Z", "2024-08-06T18:30Z"],
  ] as const)("holds the last hour of a day that ends inside a candle, %s", async (_place, timeframe, from, to) => {
    const rightEdgeTime = Date.parse(to);

    await open({ timeframe, leftEdgeTime: Date.parse(from), rightEdgeTime });

    expect(canvas.edges.left).toBe(startOfCandle(Date.parse(from), timeframe));
    expect(canvas.edges.right).toBe(startOfCandle(rightEdgeTime, timeframe));
  });

  it("never makes a candle wider than 60 pixels", async () => {
    await open({ leftEdgeTime: AUGUST, rightEdgeTime: AUGUST + 2 * HOUR });

    expect(canvas.edges.left).toBe(AUGUST);
    expect(canvas.candleWidth).toBeCloseTo(60);
  });

  it("starts at the first candle for a time before the history", async () => {
    await open({ leftEdgeTime: OLDEST - 100 * DAY });

    expect(canvas.edges.left).toBe(OLDEST);
    expect(chart.getSnapshot().isOldestVisible).toBe(true);
  });

  it("follows the newest candle for a time after the history", async () => {
    await open({ leftEdgeTime: NEWEST + DAY });

    expect(chart.currentLeftEdgeTime).toBeNull();
    expect(canvas.rules?.isFollowingNewest).toBe(true);
  });

  it("goes on to the next candle when it wasn't traded for weeks", async () => {
    const tradedAgain = AUGUST + 5000 * MINUTE_MS;
    saved.missing = [AUGUST - 5000 * MINUTE_MS, tradedAgain];

    await open({ timeframe: "1m", leftEdgeTime: AUGUST });

    expect(canvas.edges.left).toBe(tradedAgain);
    expect(chart.getSnapshot().candleToRead).not.toBeNull();
  });

  it("clears the last coin's values for a coin without candles", async () => {
    await open({ leftEdgeTime: AUGUST });

    await open({ instrument: newCoin });
    await press("PageUp", "Home", "ArrowLeft");

    expect(chart.getSnapshot()).toEqual(EMPTY_SNAPSHOT);
    expect(chart.shownView).toBeNull();
  });

  it("uses the new coin's decimals while it loads", async () => {
    await open();
    const answers = holdAnswers();

    void chart.show(viewOf({ instrument: pepe }));
    await settle();

    expect(chart.getSnapshot()).toMatchObject({
      status: "loading",
      candleToRead: null,
      priceDecimals: 8,
    });
    answers.release("1h");
  });

  it("says so when it fails, and tries again", async () => {
    answerWith(failing);
    await open();
    expect(chart.getSnapshot().status).toBe("failed");

    answerWith(async (request) => savedCandles(request));
    await chart.tryAgain();

    expect(chart.getSnapshot().status).toBe("ready");
  });
});

describe("opening in a gap", () => {
  it("starts at the first candle after it, not before it", async () => {
    // Its block still has candles from before the gap, and the next two have none.
    const nextCandle = AUGUST + 25 * DAY;
    saved.missing = [AUGUST - HOUR, nextCandle];

    await open({ timeframe: "15m", leftEdgeTime: AUGUST });

    expect(canvas.edges.left).toBe(nextCandle);
    expect(canvas.candleWidth).toBeCloseTo(8);
  });
});

describe("keeping the place", () => {
  it.each(
    TIMEFRAMES.flatMap((first) => TIMEFRAMES.map((second) => [first, second])),
  )("from %s to %s and back", async (first, second) => {
    const time = Date.parse("2024-08-05T07:35Z");
    await open({ timeframe: first, leftEdgeTime: time });

    await open({
      timeframe: second,
      leftEdgeTime: chart.currentLeftEdgeTime,
    });
    expect(chart.currentLeftEdgeTime).toBe(time);
    expect(canvas.edges.left).toBe(startOfCandle(time, second));

    await open({ timeframe: first, leftEdgeTime: chart.currentLeftEdgeTime });
    expect(chart.currentLeftEdgeTime).toBe(time);
    expect(canvas.edges.left).toBe(startOfCandle(time, first));
  });

  it("through a coin whose history starts later", async () => {
    const youngCoin = instrument({
      id: 4,
      history: { oldestOpenTime: AUGUST + 90 * DAY, newestOpenTime: NEWEST },
    });
    await open({ leftEdgeTime: AUGUST });

    await open({
      instrument: youngCoin,
      leftEdgeTime: chart.currentLeftEdgeTime,
    });
    await open({ leftEdgeTime: chart.currentLeftEdgeTime });

    expect(canvas.edges.left).toBe(AUGUST);
  });

  it("keeps the candle width, but never thinner than the timeframe allows", async () => {
    await open({ timeframe: "1d" });
    canvas.moveByHand({ from: 0, to: 1600 });
    await settle();

    await open({ timeframe: "1h", leftEdgeTime: AUGUST });

    expect(canvas.candleWidth).toBe(2);
  });

  it("takes a new place when the chart is moved", async () => {
    await open({ leftEdgeTime: AUGUST });

    canvas.drag(-10);
    await settle();

    expect(chart.currentLeftEdgeTime).toBe(AUGUST - 10 * HOUR);
  });

  it("forgets the place once the newest candle is on screen", async () => {
    await open({ leftEdgeTime: NEWEST - 10 * DAY });
    expect(chart.currentLeftEdgeTime).not.toBeNull();

    canvas.drag(300);
    await settle();

    expect(chart.currentLeftEdgeTime).toBeNull();
  });

  it("keeps it when the chart gets narrower or wider", async () => {
    await open({ leftEdgeTime: AUGUST });
    const { candleWidth } = canvas;

    for (const width of [400, 1200]) {
      canvas.resize(width);
      await settle();
      expect(canvas.edges.left).toBe(AUGUST);
      expect(chart.currentLeftEdgeTime).toBe(AUGUST);
      expect(canvas.candleWidth).toBeCloseTo(candleWidth);
    }
  });

  it("tells the page at once when another place is opened", async () => {
    await open({ leftEdgeTime: AUGUST });
    expect(chart.getSnapshot().restingLeftEdgeTime).toBe(AUGUST);

    await press("End");

    expect(chart.getSnapshot().restingLeftEdgeTime).toBeNull();
  });

  it("tells the page about it only when the chart stands still", async () => {
    await open();
    canvas.drag(-500);
    await vi.advanceTimersByTimeAsync(100);
    expect(chart.getSnapshot().restingLeftEdgeTime).toBeNull();

    await vi.advanceTimersByTimeAsync(REST_MS);

    expect(chart.getSnapshot().restingLeftEdgeTime).toBe(
      chart.currentLeftEdgeTime,
    );
    expect(chart.currentLeftEdgeTime).not.toBeNull();
  });

  it("doesn't call half a pixel of rounding a move", async () => {
    await open({
      timeframe: "1d",
      leftEdgeTime: Date.parse("2022-03-01T00:00Z"),
      rightEdgeTime: NEWEST,
    });
    const { from, to } = canvas.visibleRange ?? { from: 0, to: 0 };

    canvas.moveTo({ from: from + 1, to: to + 1 });
    await settle();

    expect(canvas.candleWidth).toBeLessThan(1);
    expect(chart.currentLeftEdgeTime).toBe(Date.parse("2022-03-01T00:00Z"));
  });
});

describe("a place with few candles after it", () => {
  const PLACE = NEWEST - 200 * MINUTE_MS;

  it("fills the screen with older candles, and still knows the way back", async () => {
    await open({ timeframe: "1m", leftEdgeTime: PLACE });
    expect(canvas.edges.left).toBe(PLACE);

    for (const timeframe of ["1d", "1h", "4h"] as const) {
      await open({ timeframe, leftEdgeTime: chart.currentLeftEdgeTime });
      expect(canvas.edges.right).toBe(startOfCandle(NEWEST, timeframe));
      expect(canvas.visibleRange?.to).toBe(canvas.candles.length + 4);
      expect(chart.currentLeftEdgeTime).toBe(PLACE);
    }

    await open({ timeframe: "1m", leftEdgeTime: chart.currentLeftEdgeTime });
    expect(canvas.edges.left).toBe(PLACE);
  });

  it("stays at the left edge while it fills half of the screen", async () => {
    // With the newest one, that is 50 of the 100 candles that fit.
    await open({ leftEdgeTime: hourOf(NEWEST) - 49 * HOUR });
    expect(canvas.edges.left).toBe(hourOf(NEWEST) - 49 * HOUR);

    await open({ leftEdgeTime: hourOf(NEWEST) - 48 * HOUR });
    expect(canvas.edges.left).toBeLessThan(hourOf(NEWEST) - 90 * HOUR);
  });

  it("counts the candles that exist, not the time", async () => {
    const place = NEWEST - 99 * MINUTE_MS;
    saved.missing = [place + 10 * MINUTE_MS, NEWEST - 10 * MINUTE_MS];

    await open({ timeframe: "1m", leftEdgeTime: place });

    expect(canvas.edges.left).toBeLessThan(place);
    expect(canvas.edges.right).toBe(NEWEST);
    expect(chart.currentLeftEdgeTime).toBe(place);
  });

  it("is kept while new candles come in, zooming with the keys and resizing", async () => {
    await open({ leftEdgeTime: PLACE });

    await refreshWith(NEWEST + 3 * HOUR);
    await press("-", "+", "+");
    canvas.resize(500);
    await settle();

    expect(canvas.edges.right).toBe(hourOf(NEWEST + 3 * HOUR));
    expect(chart.currentLeftEdgeTime).toBe(PLACE);
  });

  it("is forgotten once the chart is moved", async () => {
    await open({ leftEdgeTime: PLACE });

    canvas.drag(-200);
    await settle();

    expect(chart.currentLeftEdgeTime).toBe(canvas.edges.left);
    expect(chart.currentLeftEdgeTime).toBeLessThan(PLACE);
  });

  it("goes to the left edge when Go to asks for it, also from the filled screen", async () => {
    await open({ leftEdgeTime: PLACE });

    await open({ leftEdgeTime: PLACE, canLeaveSpace: true });

    expect(canvas.edges.left).toBe(hourOf(PLACE));
  });

  it("shows all of a young coin", async () => {
    const oldestOpenTime = NEWEST - 5 * DAY;
    const youngCoin = instrument({
      id: 4,
      history: { oldestOpenTime, newestOpenTime: NEWEST },
    });
    saved.missing = [0, oldestOpenTime];

    await open({
      instrument: youngCoin,
      timeframe: "1d",
      leftEdgeTime: NEWEST - DAY,
    });

    expect(canvas.visibleRange?.from).toBe(-0.5);
    expect(chart.currentLeftEdgeTime).toBe(NEWEST - DAY);
  });
});

describe("switching quickly", () => {
  it("reads the old candles as what they are until the new ones are there", async () => {
    await open({ leftEdgeTime: AUGUST });
    const { candleToRead } = chart.getSnapshot();
    const answers = holdAnswers();

    const shown = chart.show(viewOf({ timeframe: "1d", leftEdgeTime: AUGUST }));
    await press("ArrowLeft");
    expect(chart.getSnapshot()).toMatchObject({
      candleToRead,
      drawnTimeframe: "1h",
    });

    answers.release("1d");
    await shown;
    await settle();
    expect(chart.getSnapshot().drawnTimeframe).toBe("1d");
  });

  it("stops looking for candles in a gap for a view that was left", async () => {
    saved.missing = [AUGUST - DAY, AUGUST + 60 * DAY];
    const answers = holdAnswers();
    void chart.show(viewOf({ timeframe: "1m", leftEdgeTime: AUGUST }));
    await settle();
    await Promise.all([
      chart.show(viewOf({ timeframe: "1h" })),
      answers.release("1h"),
    ]);
    requests = [];

    answers.release("1m");
    await settle();

    expect(requests.filter(({ timeframe }) => timeframe === "1m")).toEqual([]);
  });

  it("shows the last of A, B, A, also when A answers last", async () => {
    const answers = holdAnswers();
    const views = [
      chart.show(viewOf({ timeframe: "1h" })),
      chart.show(viewOf({ timeframe: "4h" })),
      chart.show(viewOf({ timeframe: "1h" })),
    ];
    await settle();

    answers.release("4h");
    await settle();
    expect(canvas.changes).toEqual([]);

    answers.release("1h");
    await Promise.all(views);
    await settle();
    expect(canvas.changes[0]).toBe("replace");
    expect(gapBetweenCandles()).toBe(HOUR);
    expect(canvas.changes.filter((name) => name === "replace")).toHaveLength(1);
  });

  it("asks once for a block two views share", async () => {
    const answers = holdAnswers();
    void chart.show(viewOf({ leftEdgeTime: AUGUST }));
    void chart.show(viewOf({ leftEdgeTime: AUGUST + 2 * HOUR }));
    await settle();

    expect(requests).toHaveLength(1);
    answers.release("1h");
    await settle();
    expect(canvas.edges.left).toBe(AUGUST + 2 * HOUR);
  });

  it("asks again for the newest block when a minute was saved in the meantime", async () => {
    await open({ timeframe: "1h" });
    await open({ timeframe: "4h" });
    const newestOpenTime = NEWEST + MINUTE_MS;
    saved.newestOpenTime = newestOpenTime;
    requests = [];

    const history = { oldestOpenTime: OLDEST, newestOpenTime };
    await open({ timeframe: "1h", instrument: { ...btc, history } });

    expect(requests.map(({ until }) => until)).toContain(
      newestOpenTime + MINUTE_MS,
    );
  });

  it("ignores the failure of a view that was left", async () => {
    answerWith((request) =>
      request.timeframe === "4h" ? failing() : savedLater(request),
    );
    void chart.show(viewOf({ timeframe: "4h" }));
    const shown = chart.show(viewOf({ timeframe: "1h" }));
    const statuses: string[] = [];
    chart.subscribe(() => statuses.push(chart.getSnapshot().status));
    await shown;

    expect(chart.getSnapshot().status).toBe("ready");
    expect(statuses).not.toContain("failed");
  });

  it("ignores more candles for a view that was left", async () => {
    await open({ timeframe: "1m", leftEdgeTime: AUGUST });
    const answers = holdAnswers();
    canvas.drag(-900);
    await settle();
    answerWith(savedLater);
    await open({ timeframe: "1h", leftEdgeTime: AUGUST });
    const { length } = canvas.candles;

    answers.release("1m");
    await settle();

    expect(canvas.candles).toHaveLength(length);
    expect(gapBetweenCandles()).toBe(HOUR);
    expect(isUnbroken()).toBe(true);
  });

  it("doesn't load again what it already shows", async () => {
    await open({ leftEdgeTime: AUGUST });

    await chart.show(viewOf({ leftEdgeTime: AUGUST }));

    expect(canvas.changes.filter((name) => name === "replace")).toHaveLength(1);
  });
});

describe("loading more", () => {
  it("loads at least 1000 candles on both sides", async () => {
    await open({ leftEdgeTime: AUGUST });

    expect(candlesBefore(AUGUST)).toBeGreaterThanOrEqual(1000);
    expect(candlesAfter(canvas.edges.right ?? 0)).toBeGreaterThanOrEqual(1000);
    expect(canvas.edges.left).toBe(AUGUST);
  });

  it("keeps an unbroken row of candles while dragging back", async () => {
    await open();
    for (let i = 0; i < 20; i++) {
      canvas.drag(-300);
      await settle();
    }

    expect(candlesBefore(canvas.edges.left ?? 0)).toBeGreaterThanOrEqual(1000);
    expect(isUnbroken()).toBe(true);
  });

  it("stops at the first candle there is", async () => {
    await open({ timeframe: "1d" });
    for (let i = 0; i < 3; i++) {
      canvas.drag(-1000);
      await settle();
    }

    expect(canvas.candles[0]?.openTime).toBe(OLDEST);
    expect(chart.getSnapshot().isOldestVisible).toBe(true);
  });

  it("goes on past weeks without candles", async () => {
    saved.missing = [AUGUST - 9500 * MINUTE_MS, AUGUST - 400 * MINUTE_MS];
    await open({ timeframe: "1m", leftEdgeTime: AUGUST });
    canvas.drag(-450);
    await settle();

    expect(canvas.candles[0]?.openTime).toBeLessThan(AUGUST - 9500 * MINUTE_MS);
  });

  it("goes on past a block without candles", async () => {
    saved.missing = [AUGUST - 1500 * HOUR, AUGUST - 400 * HOUR];
    await open({ leftEdgeTime: AUGUST });
    canvas.drag(-450);
    await settle();

    expect(canvas.candles[0]?.openTime).toBeLessThan(AUGUST - 1500 * HOUR);
  });

  it("goes on with one side when the other fails, until Try again", async () => {
    answerWith((request) =>
      request.until < AUGUST - 100 * HOUR ? failing() : savedLater(request),
    );
    await open({ leftEdgeTime: AUGUST });
    expect(chart.getSnapshot()).toMatchObject({
      status: "ready",
      isLoadingMoreFailed: true,
    });

    canvas.drag(900);
    await settle();
    expect(candlesAfter(canvas.edges.right ?? 0)).toBeGreaterThanOrEqual(1000);
    const requestCount = requests.length;
    canvas.drag(-1);
    await settle();
    expect(requests).toHaveLength(requestCount);

    canvas.drag(-900);
    answerWith(async (request) => savedCandles(request));
    await chart.tryAgain();
    await settle();
    expect(chart.getSnapshot().isLoadingMoreFailed).toBe(false);
    expect(candlesBefore(canvas.edges.left ?? 0)).toBeGreaterThanOrEqual(1000);
  });
});

describe("dropping far-away candles", () => {
  async function dragFarBack() {
    await open({ timeframe: "1m" });
    canvas.isPointerDown = true;
    for (let i = 0; i < 20; i++) {
      canvas.drag(-900);
      await settle();
    }
  }

  it("waits until no finger is on the chart", async () => {
    await dragFarBack();
    await vi.advanceTimersByTimeAsync(REST_MS);
    expect(canvas.changes).not.toContain("drop");

    canvas.isPointerDown = false;
    canvas.events.onRelease();
    const { left } = canvas.edges;
    await vi.advanceTimersByTimeAsync(REST_MS);

    expect(canvas.changes).toContain("drop");
    expect(canvas.candles.length).toBeLessThan(10_000);
    expect(canvas.edges.left).toBe(left);
    expect(isUnbroken()).toBe(true);
  });

  it("waits until nothing is loading, or the answer would land in the wrong place", async () => {
    await dragFarBack();
    const answers = holdAnswers();
    canvas.drag(-900);
    await settle();
    for (let i = 0; i < 14; i++) {
      canvas.drag(900);
      await settle();
    }

    canvas.isPointerDown = false;
    await vi.advanceTimersByTimeAsync(REST_MS);
    answers.release("1m");
    await settle();
    await vi.advanceTimersByTimeAsync(REST_MS);

    expect(canvas.changes).toContain("drop");
    expect(isUnbroken()).toBe(true);
  });

  it("keeps the older ones right too, and gets them back", async () => {
    await dragFarBack();
    for (let i = 0; i < 14; i++) {
      canvas.drag(900);
      await settle();
    }
    const { left } = canvas.edges;
    const oldestLoaded = canvas.candles[0]?.openTime ?? 0;
    canvas.isPointerDown = false;
    await vi.advanceTimersByTimeAsync(REST_MS);
    expect(canvas.candles[0]?.openTime).toBeGreaterThan(oldestLoaded);
    expect(canvas.edges.left).toBe(left);

    for (let i = 0; i < 14; i++) {
      canvas.drag(-900);
      await settle();
    }

    expect(canvas.edges.left).toBeLessThan((left ?? 0) - 12_000 * MINUTE_MS);
    expect(isUnbroken()).toBe(true);
  });

  it("draws nothing again when all of them are near", async () => {
    canvas.width = 4000;
    await open({ timeframe: "1m", leftEdgeTime: AUGUST });
    canvas.moveByHand({ from: 1000, to: 3000 });
    await settle();
    expect(canvas.candles.length).toBeGreaterThan(12_000);
    canvas.changes.length = 0;

    await vi.advanceTimersByTimeAsync(5 * REST_MS);

    expect(canvas.changes).toEqual([]);
  });

  it("gets them back when scrolling there again", async () => {
    await dragFarBack();
    canvas.isPointerDown = false;
    await vi.advanceTimersByTimeAsync(REST_MS);
    expect(canvas.rules?.hasNewerCandles).toBe(true);

    for (let i = 0; i < 30; i++) {
      canvas.drag(900);
      await settle();
    }

    expect(canvas.edges.right).toBe(NEWEST);
    expect(chart.currentLeftEdgeTime).toBeNull();
  });
});

describe("new candles", () => {
  it("asks only for the candle that grew and the ones after it", async () => {
    await open();
    requests = [];

    await refreshWith(NEWEST + HOUR);

    expect(requests).toEqual([
      expect.objectContaining({
        count: 2,
        until: NEWEST + HOUR + MINUTE_MS,
      }),
    ]);
    expect(canvas.changes.at(-1)).toBe("update");
    expect(canvas.edges.right).toBe(hourOf(NEWEST + HOUR));
  });

  it("asks for nothing when nothing was saved", async () => {
    await open();
    requests = [];

    await refreshWith(NEWEST);

    expect(requests).toEqual([]);
  });

  it("don't move a chart that Go to opened close to the newest", async () => {
    const left = hourOf(NEWEST) - 20 * HOUR;
    await open({ leftEdgeTime: left, canLeaveSpace: true });

    await refreshWith(NEWEST + 5 * HOUR);

    expect(canvas.edges).toEqual({
      left,
      right: hourOf(NEWEST + 5 * HOUR),
    });
    expect(chart.currentLeftEdgeTime).toBe(left);
  });

  it("are asked for again after a failure", async () => {
    await open();
    answerWith(failing);
    await refreshWith(NEWEST + HOUR);
    expect(chart.getSnapshot().isUpdatingFailed).toBe(true);

    answerWith(async (request) => savedCandles(request));
    await refreshWith(NEWEST + HOUR);

    expect(chart.getSnapshot().isUpdatingFailed).toBe(false);
    expect(canvas.edges.right).toBe(hourOf(NEWEST + HOUR));
  });

  it("leave no hole when one update fails at the end of a block", async () => {
    await open({ timeframe: "1m" });
    const blockEnd = NEWEST - (NEWEST % (1000 * MINUTE_MS)) + 1000 * MINUTE_MS;
    answerWith(async (request) => {
      if (request.until <= blockEnd + 28 * MINUTE_MS && request.count !== 28) {
        return failing();
      }
      return savedCandles(request);
    });
    await refreshWith(blockEnd + 27 * MINUTE_MS);
    expect(chart.getSnapshot().isUpdatingFailed).toBe(true);

    answerWith(savedLater);
    await refreshWith(blockEnd + 27 * MINUTE_MS);

    expect(chart.getSnapshot().isUpdatingFailed).toBe(false);
    expect(canvas.edges.right).toBe(blockEnd + 27 * MINUTE_MS);
    expect(isUnbroken()).toBe(true);
  });

  it("aren't loaded before the coin list says they are there", async () => {
    saved.newestOpenTime = NEWEST + 3 * HOUR;
    await open();
    expect(canvas.edges.right).toBe(hourOf(NEWEST));

    await refreshWith(NEWEST + 3 * HOUR);

    expect(canvas.edges.right).toBe(hourOf(NEWEST + 3 * HOUR));
    expect(chart.getSnapshot().isUpdatingFailed).toBe(false);
  });

  it("keep the old picture when very many fail to load, and try again", async () => {
    await open({ timeframe: "1m" });
    answerWith(failing);
    await refreshWith(NEWEST + 5000 * MINUTE_MS);
    expect(chart.getSnapshot()).toMatchObject({
      status: "ready",
      isUpdatingFailed: true,
    });
    expect(canvas.edges.right).toBe(NEWEST);

    answerWith(savedLater);
    await refreshWith(NEWEST + 5000 * MINUTE_MS);

    expect(chart.getSnapshot().isUpdatingFailed).toBe(false);
    expect(canvas.edges.right).toBe(NEWEST + 5000 * MINUTE_MS);
    expect(isUnbroken()).toBe(true);
  });

  it.each([
    ["added at the end when one request can hold them", 999, "update"],
    ["loaded from scratch when there are more", 1000, "replace"],
  ])("are %s", async (_case, newMinutes, change) => {
    await open({ timeframe: "1m" });
    canvas.changes.length = 0;

    await refreshWith(NEWEST + newMinutes * MINUTE_MS);

    expect(canvas.changes[0]).toBe(change);
    expect(canvas.edges.right).toBe(NEWEST + newMinutes * MINUTE_MS);
    expect(isUnbroken()).toBe(true);
  });

  it("wait for scrolling when the chart is far back", async () => {
    await open({ timeframe: "1m", leftEdgeTime: AUGUST });
    canvas.changes.length = 0;

    await refreshWith(NEWEST + 5000 * MINUTE_MS);

    expect(canvas.changes).toEqual([]);
    expect(canvas.edges.left).toBe(AUGUST);
  });
});

describe("reading candles", () => {
  it("reads the last candle on screen until one is pointed at", async () => {
    await open({ leftEdgeTime: AUGUST });
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(canvas.edges.right);

    canvas.events.onPoint(AUGUST + 3 * HOUR);
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(AUGUST + 3 * HOUR);

    canvas.events.onPoint(null);
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(canvas.edges.right);
  });

  it("never reads a candle that left the screen", async () => {
    await open({ leftEdgeTime: AUGUST });
    canvas.events.onPoint(AUGUST + 3 * HOUR);

    canvas.drag(300);
    await settle();

    expect(chart.getSnapshot().candleToRead?.openTime).toBe(canvas.edges.right);
  });

  it("steps from candle to candle with the arrow keys", async () => {
    await open();

    await press("ArrowLeft", "ArrowLeft", "ArrowRight");

    const expected = hourOf(NEWEST) - HOUR;
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(expected);
    expect(canvas.pointedCandle?.openTime).toBe(expected);
  });

  it("keeps the crosshair on the chosen candle when zooming moves the candles", async () => {
    await open();
    await press("ArrowLeft");
    // The library leaves it where it was on screen, which is another candle now.
    canvas.pointedCandle = null;

    await press("-");

    expect(canvas.pointedCandle).toEqual(chart.getSnapshot().candleToRead);
    expect(canvas.pointedCandle).toMatchObject({
      openTime: hourOf(NEWEST) - HOUR,
    });
  });

  it("lets go of the chosen candle once it is off the screen", async () => {
    await open({ leftEdgeTime: AUGUST });
    await press("ArrowLeft");

    canvas.drag(300);
    await settle();
    canvas.drag(-300);
    await settle();

    expect(canvas.pointedCandle).toBeNull();
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(canvas.edges.right);
  });

  it("moves the chart along when a step leaves the screen", async () => {
    await open({ leftEdgeTime: AUGUST });
    canvas.events.onPoint(AUGUST);

    await press("ArrowLeft");

    expect(canvas.edges.left).toBe(AUGUST - HOUR);
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(AUGUST - HOUR);
  });

  it("goes to both ends of the history with Home and End", async () => {
    await open({ leftEdgeTime: AUGUST });

    await press("Home");
    expect(canvas.edges.left).toBe(OLDEST);

    await press("End");
    expect(canvas.edges.right).toBe(hourOf(NEWEST));
  });

  it("moves by screens with Page Up and Page Down", async () => {
    await open({ leftEdgeTime: AUGUST });

    await press("PageUp");
    expect(canvas.edges.left).toBe(AUGUST - 100 * HOUR);

    await press("PageDown");
    expect(canvas.edges.left).toBe(AUGUST);
  });

  it("lets go of the candle chosen with the arrow keys when moving by screens", async () => {
    await open({ leftEdgeTime: AUGUST });
    await press("ArrowLeft", "PageUp");

    expect(canvas.pointedCandle).toBeNull();
    expect(chart.getSnapshot().candleToRead?.openTime).toBe(canvas.edges.right);
  });

  it("zooms within the timeframe's limits", async () => {
    await open({ leftEdgeTime: AUGUST });

    await press(...Array<string>(20).fill("-"));
    expect(canvas.candleWidth).toBeCloseTo(2);

    await press(...Array<string>(30).fill("+"));
    expect(canvas.candleWidth).toBeCloseTo(60);
  });

  it("leaves little space after the newest candle when zooming in on it", async () => {
    canvas.width = 300;
    await open();

    await press(...Array<string>(12).fill("+"));

    // A quarter of the five candles that fit.
    expect(canvas.candleWidth).toBeCloseTo(60);
    expect(canvas.visibleRange?.to).toBeCloseTo(canvas.candles.length + 0.25);
  });

  it("zooms in on the candles, not on the empty space after them", async () => {
    const leftEdgeTime = hourOf(NEWEST) - 13 * HOUR;
    await open({ leftEdgeTime, canLeaveSpace: true });

    await press(...Array<string>(6).fill("+"));

    expect(canvas.edges.left).toBe(leftEdgeTime);
    expect(canvas.edges.right).toBe(hourOf(NEWEST));
  });

  it("shows older candles, not more empty space, when zooming out of it", async () => {
    await open({
      leftEdgeTime: hourOf(NEWEST) - 13 * HOUR,
      canLeaveSpace: true,
    });
    const spaceBefore = canvas.visibleRange?.to;

    await press("-");

    expect(canvas.edges.left).toBe(hourOf(NEWEST) - 38 * HOUR);
    expect(canvas.visibleRange?.to).toBe(spaceBefore);
  });

  it("resets to the newest candles at the normal zoom", async () => {
    await open({ leftEdgeTime: AUGUST });
    await press("+", "+", "+");

    await open({ hasNormalZoom: true });

    expect(canvas.edges.right).toBe(hourOf(NEWEST));
    expect(canvas.candleWidth).toBeCloseTo(8);
    expect(chart.currentLeftEdgeTime).toBeNull();
  });

  it("resets the zoom while already at the newest candles", async () => {
    await open();
    await press("-", "-");

    await open({ hasNormalZoom: true });

    expect(canvas.candleWidth).toBeCloseTo(8);
  });

  it("leaves every other key alone", async () => {
    await open();

    expect(chart.handleKey("Tab")).toBe(false);
    expect(chart.handleKey("constructor")).toBe(false);
  });
});

describe("live candles", () => {
  /** Half a minute after the newest saved one ended. */
  const NOW = NEWEST + 1.5 * MINUTE_MS;

  beforeEach(() => {
    vi.setSystemTime(NOW);
    binance.isUp = true;
    binance.answerCandles = async () => {
      const { searchParams } = binance.requests.at(-1)?.url ?? new URL("x:");
      const timeframe = searchParams.get("interval") as ChartView["timeframe"];
      const start = Number(searchParams.get("startTime"));
      return candlesAnswer(
        openTimes(timeframe, start, NOW).map((time) => candle(time, "200")),
      );
    };
  });

  it("connect only once the first saved candles are there", async () => {
    const answers = holdAnswers();
    void chart.show(viewOf());
    await settle();
    expect(binance.sockets).toHaveLength(0);

    answers.release("1h");
    await settle();

    expect(binance.sockets).toHaveLength(1);
    expect(chart.getSnapshot().liveStatus).toBe("live");
  });

  it("don't connect when those can't be loaded, until Try again works", async () => {
    answerWith(failing);
    void chart.show(viewOf());
    await vi.advanceTimersByTimeAsync(10_000);
    expect(chart.getSnapshot().status).toBe("failed");
    expect(binance.sockets).toHaveLength(0);

    answerWith(savedLater);
    await chart.tryAgain();
    await settle();

    expect(binance.sockets).toHaveLength(1);
  });

  it("don't connect for a coin that stopped trading before Try again", async () => {
    answerWith(failing);
    void chart.show(viewOf());
    await vi.advanceTimersByTimeAsync(10_000);
    await chart.refresh({ ...btc, isTrading: false }, false);

    answerWith(savedLater);
    await chart.tryAgain();
    await settle();

    expect(chart.getSnapshot().status).toBe("ready");
    expect(binance.sockets).toHaveLength(0);
  });

  it("start from the newest saved minute on the chart, not the one in the coin list", async () => {
    await open({ timeframe: "1m" });
    answerWith(failing);
    await refreshWith(NEWEST + 5 * MINUTE_MS);

    binance.socket.drop();
    await vi.advanceTimersByTimeAsync(1100);

    const start = binance.requests.at(-1)?.url.searchParams.get("startTime");
    expect(start).toBe(String(NEWEST));
  });

  it.each(
    TIMEFRAMES,
  )("move the newest candle and start the next one, %s", async (timeframe) => {
    const { lengthMs } = TIMEFRAME_RULES[timeframe];
    const newest = startOfCandle(NOW, timeframe);
    await open({ timeframe });
    expect(closeAt(newest)).toBe(200);
    expect(isUnbroken()).toBe(true);

    await tick(newest, "205.5");
    expect(closeAt(newest)).toBe(205.5);
    expect(chart.getSnapshot()).toMatchObject({
      candleToRead: { openTime: newest, close: 205.5 },
      livePrice: { price: "205.5", isLive: true },
    });

    await tick(newest + lengthMs, "206");

    expect(closeAt(newest)).toBe(205.5);
    expect(canvas.edges.right).toBe(newest + lengthMs);
    expect(isUnbroken()).toBe(true);
  });

  it("show a candle as finished before our server saved it, also after a switch", async () => {
    // The 5-minute candle of 06:15 ended, and our server has it up to 06:17.
    vi.setSystemTime(Date.parse("2026-12-28T06:20:10Z"));
    const finished = Date.parse("2026-12-28T06:15Z");
    await open({ timeframe: "15m" });
    binance.answerCandles = async () =>
      candlesAnswer([
        candle(finished, "300"),
        candle(finished + 5 * MINUTE_MS, "301"),
      ]);

    await open({ timeframe: "5m" });

    expect(closeAt(finished)).toBe(300);
    expect(closeAt(finished + 5 * MINUTE_MS)).toBe(301);
  });

  it("give way to the saved ones", async () => {
    await open({ timeframe: "1m" });
    expect(closeAt(NEWEST + MINUTE_MS)).toBe(200);

    await refreshWith(NEWEST + MINUTE_MS);
    await tick(NEWEST + 2 * MINUTE_MS, "207");

    expect(closeAt(NEWEST + MINUTE_MS)).toBe(101.5);
    expect(closeAt(NEWEST + 2 * MINUTE_MS)).toBe(207);
  });

  it("aren't drawn again when the saved one is the same", async () => {
    await open({ timeframe: "1m" });
    await tick(NEWEST + MINUTE_MS, "101.5");
    canvas.changes.length = 0;

    await refreshWith(NEWEST + MINUTE_MS);

    expect(canvas.changes).toEqual([]);
  });

  it("stay while older candles load and far ones are dropped", async () => {
    await open({ timeframe: "1m" });
    for (let i = 0; i < 40 && !canvas.changes.includes("drop"); i++) {
      canvas.drag(-900);
      await settle();
      canvas.drag(900);
      await vi.advanceTimersByTimeAsync(REST_MS);
      canvas.drag(-500);
      await settle();
    }

    expect(canvas.changes).toContain("drop");
    await press("End");

    expect(closeAt(NEWEST + MINUTE_MS)).toBe(200);
    expect(isUnbroken()).toBe(true);
  });

  it("stay when a new block starts while the newest is just off screen", async () => {
    const blockStart = Math.ceil(NEWEST / BLOCK_MS) * BLOCK_MS;
    saved.newestOpenTime = blockStart - MINUTE_MS;
    vi.setSystemTime(blockStart + MINUTE_MS);
    binance.answerCandles = async () =>
      candlesAnswer([
        candle(blockStart - MINUTE_MS),
        candle(blockStart, "200"),
      ]);
    await open({
      instrument: btcSavedUntil(blockStart - MINUTE_MS),
      timeframe: "1m",
    });
    canvas.drag(-30);
    await vi.advanceTimersByTimeAsync(REST_MS);
    await tick(blockStart + MINUTE_MS, "201");
    canvas.changes.length = 0;

    await refreshWith(blockStart);

    // Once, so they weren't gone for a moment.
    expect(canvas.changes).toEqual(["update"]);
    expect(closeAt(blockStart)).toBe(101.5);
    expect(closeAt(blockStart + MINUTE_MS)).toBe(201);
  });

  it("wait while the chart is at an old date, and join once it is back", async () => {
    await open({ timeframe: "1m", leftEdgeTime: AUGUST });
    await tick(NEWEST + MINUTE_MS, "209");
    expect(chart.getSnapshot().livePrice?.price).toBe("209");
    expect(closeAt(NEWEST + MINUTE_MS)).toBeUndefined();

    await press("End");

    expect(closeAt(NEWEST + MINUTE_MS)).toBe(209);
    expect(isUnbroken()).toBe(true);
    expect(binance.sockets).toHaveLength(1);
  });

  describe("while the canvas is still moving, as in a hidden tab", () => {
    let finishDrawing: () => void;

    beforeEach(async () => {
      await open({ timeframe: "1m" });
      const drawing = Promise.withResolvers<void>();
      finishDrawing = drawing.resolve;
      canvas.moveTo = (range) => {
        canvas.visibleRange = range;
        void drawing.promise.then(() => canvas.events.onView());
      };
      // As "Reset chart" does.
      void chart.show(viewOf({ timeframe: "1m", hasNormalZoom: true }));
      await settle();
      canvas.settled = () => drawing.promise;
      canvas.changes.length = 0;
      await tick(NEWEST + MINUTE_MS, "210");
      await tick(NEWEST + MINUTE_MS, "211");
    });

    it("only change the price, and are drawn once after it", async () => {
      expect(chart.getSnapshot().livePrice?.price).toBe("211");
      expect(canvas.changes).toEqual([]);

      finishDrawing();
      await settle();

      const updates = canvas.changes.filter((name) => name === "update");
      expect(updates).toHaveLength(1);
      expect(closeAt(NEWEST + MINUTE_MS)).toBe(211);
    });

    it("are forgotten when another coin is opened meanwhile", async () => {
      binance.isUp = false;
      void chart.show(viewOf({ instrument: pepe, timeframe: "1m" }));
      await settle();

      finishDrawing();
      await settle();

      expect(closeAt(NEWEST + MINUTE_MS)).toBeUndefined();
    });
  });

  it("don't stay for another coin", async () => {
    await open({ timeframe: "1m" });
    binance.isUp = false;

    await open({ instrument: pepe, timeframe: "1m" });

    expect(closeAt(NEWEST + MINUTE_MS)).toBeUndefined();
  });

  it("don't count as a move, so the chart comes to rest while prices tick", async () => {
    await open();
    canvas.drag(-300);

    for (let i = 0; i < 10; i++) {
      await tick(hourOf(NOW), String(210 + i));
      await vi.advanceTimersByTimeAsync(REST_MS / 4);
    }

    expect(chart.getSnapshot().restingLeftEdgeTime).not.toBeNull();
  });

  it("belong to one coin and timeframe", async () => {
    await open();
    const { socket } = binance;
    await open({ instrument: pepe, timeframe: "1m" });
    expect(socket.isClosed).toBe(true);

    socket.sendCandle(candle(hourOf(NOW), "999"), 9);
    await settle();

    expect(chart.getSnapshot().livePrice).toMatchObject({
      instrumentId: pepe.id,
      price: "200",
    });
    expect(binance.openSockets).toHaveLength(1);
  });

  it("keep the price live for 3 seconds after a switch of timeframe", async () => {
    await open();
    binance.isUp = false;

    await open({ timeframe: "5m" });
    expect(chart.getSnapshot().livePrice?.isLive).toBe(true);
    await vi.advanceTimersByTimeAsync(3000);

    expect(chart.getSnapshot().livePrice?.isLive).toBe(false);
    expect(chart.getSnapshot().liveStatus).toBe("lost");
  });

  it("get 3 seconds to connect for another coin, also after a lost connection", async () => {
    await open();
    binance.isUp = false;
    binance.socket.drop();
    await vi.advanceTimersByTimeAsync(10_000);

    await open({ instrument: pepe });
    await vi.advanceTimersByTimeAsync(2900);

    expect(chart.getSnapshot().liveStatus).toBe("connecting");
  });

  it("leave with the last coin's candle and decimals, all at once", async () => {
    await open();
    const firstSnapshots: ReturnType<typeof chart.getSnapshot>[] = [];
    chart.subscribe(() => firstSnapshots.push(chart.getSnapshot()));

    void chart.show(viewOf({ instrument: pepe }));

    expect(firstSnapshots[0]).toMatchObject({
      livePrice: null,
      candleToRead: null,
      priceDecimals: 8,
    });
  });

  it("never show the last coin's price", async () => {
    await open();
    binance.isUp = false;

    await open({ instrument: pepe });

    expect(chart.getSnapshot().livePrice).toBeNull();
  });

  it.each([
    ["was removed", btc, true],
    ["stopped trading", { ...btc, isTrading: false }, false],
  ])("stop for a coin that %s, and start again when it is back", async (_what, coin, isRemoved) => {
    await open();
    await tick(hourOf(NOW), "208");

    await chart.refresh(coin, isRemoved);
    expect(binance.openSockets).toHaveLength(0);
    expect(chart.getSnapshot()).toMatchObject({
      liveStatus: "off",
      livePrice: { isLive: false },
    });
    expect(closeAt(hourOf(NOW))).toBe(208);

    const history = {
      oldestOpenTime: OLDEST,
      newestOpenTime: NEWEST + 5 * MINUTE_MS,
    };
    saved.newestOpenTime = history.newestOpenTime;
    await chart.refresh({ ...coin, history }, isRemoved);
    await settle();
    expect(closeAt(hourOf(NOW))).toBe(101.5);

    await chart.refresh({ ...btc, history }, false);
    await settle();
    expect(chart.getSnapshot().liveStatus).toBe("live");
  });

  it("connect for another coin after one that was removed", async () => {
    await open();
    await chart.refresh(btc, true);

    await open({ instrument: pepe });

    expect(chart.getSnapshot().liveStatus).toBe("live");
  });

  it("give way to newer saved ones while the connection is lost", async () => {
    await open({ timeframe: "1m" });
    binance.isUp = false;
    binance.socket.drop();

    await refreshWith(NEWEST + 5 * MINUTE_MS);

    expect(closeAt(NEWEST + MINUTE_MS)).toBe(101.5);
    expect(canvas.candles.at(-1)?.openTime).toBe(NEWEST + 5 * MINUTE_MS);
  });
});

describe("news while candles are loading", () => {
  it("is loaded once the first picture is there", async () => {
    const history = {
      oldestOpenTime: NEWEST - 50 * MINUTE_MS,
      newestOpenTime: NEWEST,
    };
    const youngCoin = { ...btc, history };
    const answers = holdAnswers();
    void chart.show(viewOf({ instrument: youngCoin, timeframe: "1m" }));
    await settle();
    await refreshWith(NEWEST + 2 * MINUTE_MS, history.oldestOpenTime);

    answers.release("1m");
    await settle();

    expect(canvas.candles.at(-1)?.openTime).toBe(NEWEST + 2 * MINUTE_MS);
  });

  it("is loaded once the newer candles are there", async () => {
    await open({ timeframe: "1m", leftEdgeTime: NEWEST - 2500 * MINUTE_MS });
    expect(isHoldingNewest()).toBe(false);
    const answers = holdAnswers();
    canvas.drag(900);
    await settle();
    await refreshWith(NEWEST + 2 * MINUTE_MS);

    answers.release("1m");
    await settle();

    expect(canvas.candles.at(-1)?.openTime).toBe(NEWEST + 2 * MINUTE_MS);
  });
});

function viewOf(changes: Partial<ChartView> = {}): ChartView {
  return { instrument: btc, timeframe: "1h", leftEdgeTime: null, ...changes };
}

/** Show it and wait until everything around it has loaded too. */
async function open(changes: Partial<ChartView> = {}): Promise<void> {
  await chart.show(viewOf(changes));
  await settle();
}

async function refreshWith(
  newestOpenTime: number,
  oldestOpenTime = OLDEST,
): Promise<void> {
  saved.newestOpenTime = newestOpenTime;
  await chart.refresh(
    { ...btc, history: { oldestOpenTime, newestOpenTime } },
    false,
  );
  await settle();
}

function btcSavedUntil(newestOpenTime: number): Instrument {
  return { ...btc, history: { oldestOpenTime: OLDEST, newestOpenTime } };
}

/** Binance sends a newer version of this candle. */
async function tick(openTime: number, close: string): Promise<void> {
  tradeCount += 1;
  binance.socket.sendCandle(candle(openTime, close), tradeCount);
  await settle();
}

async function press(...keys: string[]): Promise<void> {
  for (const key of keys) {
    expect(chart.handleKey(key)).toBe(true);
    await settle();
  }
}

/** Long enough for every answer and frame, too short for the chart to count as standing still. */
async function settle(): Promise<void> {
  await vi.advanceTimersByTimeAsync(5);
}

function answerWith(
  answer: (request: CandlesRequest) => Promise<Candle[]>,
): void {
  vi.mocked(listCandles).mockImplementation((request) => {
    requests.push(request);
    return answer(request);
  });
}

/** Answers wait until their timeframe is released. */
function holdAnswers() {
  const waiting: { timeframe: string; send: () => void }[] = [];
  answerWith(
    (request) =>
      new Promise((resolve) =>
        waiting.push({
          timeframe: request.timeframe,
          send: () => resolve(savedCandles(request)),
        }),
      ),
  );
  return {
    release(timeframe: string) {
      answerWith(async (request) => savedCandles(request));
      for (const answer of waiting) {
        if (answer.timeframe === timeframe) {
          answer.send();
        }
      }
    },
  };
}

function savedCandles({ timeframe, until, count }: CandlesRequest): Candle[] {
  const { lengthMs } = TIMEFRAME_RULES[timeframe];
  const [missingFrom, missingUntil] = saved.missing;
  const start = Math.max(
    startOfCandle(until - 1, timeframe) - (count - 1) * lengthMs,
    startOfCandle(OLDEST, timeframe),
  );
  const end = Math.min(until, saved.newestOpenTime + MINUTE_MS);
  return openTimes(timeframe, start, end)
    .filter((time) => time < missingFrom || time >= missingUntil)
    .map((time) => candle(time));
}

const savedLater = async (request: CandlesRequest) => savedCandles(request);

const failing = () => Promise.reject(apiError(500, "internal_error"));

function startOfCandle(time: number, timeframe: ChartView["timeframe"]) {
  return time - (time % TIMEFRAME_RULES[timeframe].lengthMs);
}

const hourOf = (time: number) => startOfCandle(time, "1h");

const isHoldingNewest = () => canvas.candles.at(-1)?.openTime === NEWEST;

const closeAt = (time: number) =>
  canvas.candles.find(({ openTime }) => openTime === time)?.close;

const candlesBefore = (time: number) =>
  canvas.candles.filter(({ openTime }) => openTime < time).length;

const candlesAfter = (time: number) =>
  canvas.candles.filter(({ openTime }) => openTime > time).length;

const gapBetweenCandles = () =>
  (canvas.candles[1]?.openTime ?? 0) - (canvas.candles[0]?.openTime ?? 0);

function isUnbroken(): boolean {
  const gap = gapBetweenCandles();
  return canvas.candles.every(
    ({ openTime }, index) =>
      index === 0 ||
      openTime - (canvas.candles[index - 1]?.openTime ?? 0) === gap,
  );
}
