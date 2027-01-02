import type { CandleCanvas } from "@/features/chart/engine/candle-chart";
import type {
  CanvasEvents,
  VisibleRange,
} from "@/features/chart/engine/canvas/chart-canvas";
import type { Candle } from "@/features/chart/types";

/** Keeps what `CandleChart` draws, and moves like the real one: adding or dropping candles leaves the view in place. */
export class FakeCanvas implements CandleCanvas {
  width = 800;
  isPointerDown = false;
  visibleRange: VisibleRange | null = null;
  candles: readonly Candle[] = [];
  rules: Parameters<CandleCanvas["applyRules"]>[0] | null = null;
  /** The name of every call that changed the candles. */
  readonly changes: string[] = [];

  constructor(readonly events: CanvasEvents) {}

  get candleWidth(): number {
    const { from, to } = this.visibleRange ?? { from: 0, to: 100 };
    return this.width / (to - from);
  }

  /** The first and last candle on screen. */
  get edges(): { left: number | undefined; right: number | undefined } {
    const { from, to } = this.visibleRange ?? { from: 0, to: 0 };
    const lastIndex = Math.min(Math.floor(to), this.candles.length - 1);
    return {
      left: this.candles[Math.max(0, Math.round(from + 0.5))]?.openTime,
      right: this.candles[lastIndex]?.openTime,
    };
  }

  /** Drag by this many candles: positive goes to newer ones. */
  drag(candleCount: number): void {
    const { from, to } = this.visibleRange ?? { from: 0, to: 0 };
    const newestTo = Math.max(to, this.candles.length + 4);
    const step = Math.min(Math.max(candleCount, -0.5 - from), newestTo - to);
    this.moveByHand({ from: from + step, to: to + step });
  }

  moveByHand(range: VisibleRange): void {
    this.events.onInput();
    this.moveTo(range);
  }

  settled = () => Promise.resolve();
  nextFrame = () => Promise.resolve();
  destroy = () => {};

  applyRules(rules: Parameters<CandleCanvas["applyRules"]>[0]): void {
    this.rules = rules;
  }

  replaceCandles(candles: readonly Candle[], range: VisibleRange): void {
    this.changes.push("replace");
    this.candles = candles;
    this.moveTo(range);
  }

  addCandles(candles: readonly Candle[]): void {
    this.changes.push("add");
    const oldFirst = this.candles[0]?.openTime;
    const addedAtStart = candles.findIndex(
      ({ openTime }) => openTime === oldFirst,
    );
    this.candles = candles;
    this.shift(Math.max(0, addedAtStart));
  }

  updateNewest(candles: readonly Candle[]): void {
    this.changes.push("update");
    const newCount = candles.length - this.candles.length;
    this.candles = candles;
    // Like the real one, it doesn't report a view when only values changed.
    if (newCount !== 0) {
      this.shift(this.rules?.isFollowingNewest ? newCount : 0);
    }
  }

  dropCandles(candles: readonly Candle[], droppedAtStartCount: number): void {
    this.changes.push("drop");
    this.candles = candles;
    this.shift(-droppedAtStartCount);
  }

  moveTo(range: VisibleRange): void {
    // Like the real one, it never shows space before the oldest candle.
    const step = Math.max(0, -0.5 - range.from);
    this.visibleRange = { from: range.from + step, to: range.to + step };
    queueMicrotask(() => this.events.onView());
  }

  scrollBy(candleCount: number): void {
    this.drag(candleCount);
  }

  zoomOneStep(direction: "in" | "out", fixedEdge: "left" | "right"): void {
    const { from, to } = this.visibleRange ?? { from: 0, to: 0 };
    const candleCount = (to - from) / (direction === "in" ? 1.1 : 0.9);
    this.moveByHand(
      fixedEdge === "left"
        ? { from, to: from + candleCount }
        : { from: to - candleCount, to },
    );
  }

  resize(width: number): void {
    const { to } = this.visibleRange ?? { to: 0 };
    const candleCount = width / this.candleWidth;
    this.width = width;
    this.visibleRange = { from: to - candleCount, to };
    this.events.onResize();
  }

  private shift(step: number): void {
    const { from, to } = this.visibleRange ?? { from: 0, to: 0 };
    this.moveTo({ from: from + step, to: to + step });
  }
}
