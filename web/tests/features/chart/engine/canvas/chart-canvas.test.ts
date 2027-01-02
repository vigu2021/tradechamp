import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChartCanvas } from "@/features/chart/engine/canvas/chart-canvas";
import { MINUTE_MS } from "@/features/chart/timeframes";
import { candle, openTimes } from "@/tests/features/chart/builders";
import {
  closeScreen,
  nextFrames,
  openScreen,
  type Screen,
} from "@/tests/features/chart/real-screen";

const HOUR = 60 * MINUTE_MS;
const candles = openTimes("1h", 0, 2000 * HOUR).map((time) => candle(time));
const events = {
  onView: vi.fn(),
  onResize: vi.fn(),
  onPoint: vi.fn(),
  onRelease: vi.fn(),
  onInput: vi.fn(),
};

let container: HTMLElement;
let canvas: ChartCanvas;
let screen: Screen;

beforeEach(async () => {
  vi.clearAllMocks();
  screen = openScreen();
  container = screen.container;
  canvas = new ChartCanvas(container, events);
  await screen.resizeTo(900);
});

afterEach(() => {
  canvas.destroy();
  closeScreen(screen);
});

describe("the range on screen", () => {
  it.each([
    ["in the middle", 499.5, 100],
    ["at the oldest candle", -0.5, 100],
    ["with wide candles", 499.5, 20],
  ])("is exactly the one asked for, %s", async (_place, from, candleCount) => {
    await show({ from, to: from + candleCount });

    expect(canvas.visibleRange?.from).toBeCloseTo(from);
    expect(canvas.visibleRange?.to).toBeCloseTo(from + candleCount);
    expect(canvas.candleWidth).toBeCloseTo(canvas.width / candleCount);
  });

  it("stays the same however often it is asked for again", async () => {
    await show({ from: 499.5, to: 520 });
    const { candleWidth } = canvas;

    for (let i = 0; i < 20; i++) {
      canvas.moveTo(canvas.visibleRange ?? { from: 0, to: 0 });
      await nextFrames();
    }

    expect(canvas.candleWidth).toBeCloseTo(candleWidth);
    expect(canvas.visibleRange?.from).toBeCloseTo(499.5);
  });

  it("stays in place when far-away candles are dropped", async () => {
    await show({ from: 999.5, to: 1099.5 });

    canvas.dropCandles(candles.slice(500), 500);
    await nextFrames();

    expect(canvas.visibleRange?.from).toBeCloseTo(499.5);
    expect(canvas.visibleRange?.to).toBeCloseTo(599.5);
  });
});

describe("the ends of the loaded candles", () => {
  it("stop the chart on either side, with newer candles not loaded", async () => {
    await show({ from: 999.5, to: 1099.5 });

    canvas.scrollBy(5000);
    await nextFrames();
    expect(canvas.visibleRange?.to).toBeCloseTo(candles.length - 0.5);

    canvas.scrollBy(-5000);
    await nextFrames();
    expect(canvas.visibleRange?.from).toBeCloseTo(-0.5);
  });

  it.each([
    ["near it", 1499.5, 50],
    ["with one big scroll from the middle", 599.5, 5000],
  ])("stop the chart at the newest one at the smallest candle width too, %s", async (_place, from, candleCount) => {
    await show({ from, to: from + 500 });
    expect(canvas.candleWidth).toBeCloseTo(2);

    canvas.scrollBy(candleCount);
    await nextFrames();

    expect(canvas.visibleRange?.to).toBeCloseTo(candles.length - 0.5);
  });

  it.each([
    ["wide", 100],
    ["the thinnest", 500],
  ])("stop a scroll at once, so a key pressed right after it starts from there, with %s candles", async (_width, candleCount) => {
    await show({ from: 1999.5 - candleCount, to: 1999.5 });

    canvas.scrollBy(50);
    expect(canvas.visibleRange?.to).toBeCloseTo(candles.length - 0.5);
    canvas.scrollBy(-20);
    await nextFrames();

    expect(canvas.visibleRange?.to).toBeCloseTo(candles.length - 20.5);
  });

  it("stop the chart again once newer candles filled the empty part after them", async () => {
    await show({ from: -0.5, to: 399.5 }, candles.slice(0, 300));
    expect(canvas.visibleRange?.from).toBeCloseTo(-0.5);
    expect(canvas.visibleRange?.to).toBeCloseTo(399.5);

    canvas.addCandles(candles.slice(0, 1000));
    await nextFrames();
    canvas.scrollBy(5000);
    await nextFrames();

    expect(canvas.visibleRange?.to).toBeCloseTo(999.5);
  });
});

describe("the empty part after the last loaded candle", () => {
  it.each([
    ["before", candles.slice(500, 800)],
    ["after", candles.slice(0, 800)],
  ])("never gets wider by scrolling, %s older candles arrive", async (_moment, loadedCandles) => {
    await show({ from: -0.5, to: 399.5 }, candles.slice(500, 800));
    canvas.addCandles(loadedCandles);
    await nextFrames();
    const rightEdge = loadedCandles.length + 99.5;
    expect(canvas.visibleRange?.to).toBeCloseTo(rightEdge);

    canvas.scrollBy(50);
    await nextFrames();
    expect(canvas.visibleRange?.to).toBeCloseTo(rightEdge);

    canvas.scrollBy(5000);
    await nextFrames();
    expect(canvas.visibleRange?.to).toBeCloseTo(rightEdge);
  });

  it("keeps only what newer candles leave of it", async () => {
    await show({ from: -0.5, to: 399.5 }, candles.slice(0, 300));

    canvas.addCandles(candles.slice(0, 340));
    await nextFrames();
    expect(canvas.visibleRange?.to).toBeCloseTo(399.5);
    canvas.scrollBy(5000);
    await nextFrames();

    expect(canvas.visibleRange?.to).toBeCloseTo(399.5);
  });
});

describe("the smallest candle width", () => {
  it.each([
    ["the newest loaded candle", 1880],
    ["the oldest loaded candle", 20],
    ["the middle", 1000],
  ])("holds near %s, with newer candles not loaded", async (_place, from) => {
    await show({ from, to: from + 100 });

    for (let i = 0; i < 40; i++) {
      turnWheel(100);
      await nextFrames();
      expect(canvas.candleWidth).toBeGreaterThanOrEqual(2);
    }

    expect(canvas.candleWidth).toBeCloseTo(2);
  });

  it("is reached when all loaded candles fit on a wide screen, with newer candles not loaded", async () => {
    await screen.resizeTo(2560);
    await show({ from: 499.5, to: 820 }, candles.slice(0, 1000));

    for (let i = 0; i < 40; i++) {
      turnWheel(100);
      await nextFrames();
    }

    expect(canvas.candleWidth).toBeCloseTo(2);
  });
});

describe("another chart on the same canvas", () => {
  it("lets daily candles get thinner than the ones before", async () => {
    await show({ from: 499.5, to: 599.5 });

    await show({ from: 99.5, to: 1599.5 }, candles, { timeframe: "1d" });

    expect(canvas.candleWidth).toBeLessThan(1);
  });

  it("moves along with new candles only while it follows the newest", async () => {
    const shownCandles = candles.slice(0, -1);
    const range = { from: 1899.5, to: 1999.5 };
    const hasNewerCandles = false;
    await show(range, shownCandles, {
      isFollowingNewest: true,
      hasNewerCandles,
    });
    await show(range, shownCandles, { hasNewerCandles });

    canvas.updateNewest(candles, 1);
    await nextFrames();

    expect(canvas.visibleRange?.from).toBeCloseTo(1899.5);
  });
});

describe("telling about changes", () => {
  it("says that it was resized instead of moved", async () => {
    await show({ from: 499.5, to: 599.5 });
    events.onView.mockClear();

    await screen.resizeTo(600);

    expect(events.onResize).toHaveBeenCalledTimes(1);
    expect(events.onView).not.toHaveBeenCalled();
  });

  it("is released only when the last finger is lifted", () => {
    container.dispatchEvent(new Event("touchstart"));

    window.dispatchEvent(
      new PointerEvent("pointerup", { pointerType: "touch" }),
    );
    window.dispatchEvent(touchEnd(1));
    expect(canvas.isPointerDown).toBe(true);

    window.dispatchEvent(touchEnd(0));
    expect(canvas.isPointerDown).toBe(false);
    expect(events.onRelease).toHaveBeenCalledTimes(1);
  });
});

it("draws a coin that trades trillions a day", async () => {
  const [first = candle(0)] = candles;

  await expect(
    show({ from: -0.5, to: 99.5 }, [{ ...first, volume: 183e12 }]),
  ).resolves.toBeUndefined();
});

async function show(
  range: { from: number; to: number },
  shownCandles = candles,
  rules: Partial<Parameters<ChartCanvas["applyRules"]>[0]> = {},
): Promise<void> {
  canvas.applyRules({
    timeframe: "1h",
    isFollowingNewest: false,
    hasNewerCandles: true,
    priceDecimals: 2,
    ...rules,
  });
  canvas.replaceCandles(shownCandles, range);
  await nextFrames();
}

function turnWheel(deltaY: number): void {
  const chart = container.firstElementChild;
  chart?.dispatchEvent(
    new WheelEvent("wheel", { deltaY, clientX: 400, bubbles: true }),
  );
}

function touchEnd(fingersLeft: number): Event {
  return Object.assign(new Event("touchend"), {
    touches: Array(fingersLeft).fill({}),
  });
}
