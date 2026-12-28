import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChartCanvas } from "@/features/market-data/chart/chart-canvas";
import { MINUTE_MS } from "@/features/market-data/timeframes";
import { candle, openTimes } from "@/tests/features/market-data/builders";

/** These run the real `lightweight-charts`, which only needs somewhere to draw and a size. */
const HOUR = 60 * MINUTE_MS;
const FRAMES_MS = 50;
const candles = openTimes("1h", 0, 2000 * HOUR).map((time) => candle(time));
const events = {
  onView: vi.fn(),
  onResize: vi.fn(),
  onPoint: vi.fn(),
  onRelease: vi.fn(),
};

let container: HTMLElement;
let canvas: ChartCanvas;
let resizeTo: (width: number) => Promise<void>;

beforeEach(async () => {
  vi.clearAllMocks();
  vi.useFakeTimers({
    toFake: [
      "requestAnimationFrame",
      "cancelAnimationFrame",
      "setTimeout",
      "clearTimeout",
      "performance",
    ],
  });
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    drawingNothing(),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly report: (entries: unknown[]) => void) {}
      observe(target: Element) {
        if (target === container) {
          resizeTo = async (width) => {
            this.report([{ contentRect: { width, height: 600 }, target }]);
            await nextFrames();
          };
        }
      }
      unobserve() {}
      disconnect() {}
    },
  );

  container = document.createElement("div");
  document.body.append(container);
  for (const name of [
    "page",
    "soft",
    "target",
    "stop",
    "edge",
    "raised",
    "panel",
    "line",
  ]) {
    container.style.setProperty(`--color-${name}`, "#112233");
  }
  canvas = new ChartCanvas(container, events);
  await resizeTo(900);
});

afterEach(() => {
  canvas.destroy();
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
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
});

describe("telling about changes", () => {
  it("says that it was resized instead of moved", async () => {
    await show({ from: 499.5, to: 599.5 });
    events.onView.mockClear();

    await resizeTo(600);

    expect(events.onResize).toHaveBeenCalledTimes(1);
    expect(events.onView).not.toHaveBeenCalled();
  });

  it("is released only when the last finger is lifted", () => {
    container.dispatchEvent(new Event("touchstart"));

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
): Promise<void> {
  canvas.applyRules({
    timeframe: "1h",
    isFollowingNewest: false,
    hasNewerCandles: true,
    priceDecimals: 2,
  });
  canvas.replaceCandles(shownCandles, range);
  await nextFrames();
}

async function nextFrames(): Promise<void> {
  await vi.advanceTimersByTimeAsync(FRAMES_MS);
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

/** Accepts every drawing call and does nothing. */
function drawingNothing() {
  const context: CanvasRenderingContext2D = new Proxy(
    {} as CanvasRenderingContext2D,
    {
      get: (_context, name) =>
        name === "measureText"
          ? () => ({
              width: 40,
              actualBoundingBoxAscent: 5,
              actualBoundingBoxDescent: 5,
            })
          : () => context,
      set: () => true,
    },
  );
  return context;
}
