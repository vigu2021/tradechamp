import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  createChartEx,
  type DeepPartial,
  HistogramSeries,
  type IChartApiBase,
  type ISeriesApi,
  type LogicalRange,
  type TickMarkType,
  type Time,
  type TimeChartOptions,
  type UTCTimestamp,
} from "lightweight-charts";

import {
  formatTimeMark,
  LocalTimeScale,
} from "@/features/chart/engine/canvas/local-time-scale";
import { axisPriceFormat } from "@/features/chart/price-format";
import { formatCandleTime } from "@/features/chart/time-format";
import { TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Candle } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

const SECOND_MS = 1000;
/** Wide enough to read one candle. */
const MAX_CANDLE_WIDTH = 60;
/** Adding this many one by one is quicker than drawing everything again. */
const MAX_SINGLE_UPDATES = 10;
/** The library ignores the smallest candle width while both ends are closed, so the farther one opens before that. */
const NEARLY_SMALLEST = 1.3;
/** The library's development build refuses values above 90 trillion, and PEPE trades more in a day. Only the bars' height uses it. */
const VOLUME_UNIT = 1_000_000;
const VOLUME_HEIGHT = 0.18;
/** Between the candles and the volume. The page puts its notes there, so they cover neither. */
const FREE_STRIP_HEIGHT = 0.08;
/** In pixels: the values over the top left take three lines on a phone. */
const READOUT_HEIGHT = 62;
/** On a phone held sideways they take one line, and the candles need the height. */
const MAX_READOUT_SHARE = 0.15;
const FAINT = "38";
/** What the library makes of a wheel turned by one line: how far it moves, and how many lines are a full zoom step. */
const PIXELS_PER_WHEEL_LINE = 25.6;
const WHEEL_LINES_PER_ZOOM_STEP = 4;

/** Places on the chart, counted in candles from the oldest loaded one. Candle 3 reaches from 2.5 to 3.5. */
export type VisibleRange = { from: number; to: number };

export type CanvasEvents = {
  /** What is on screen changed, by hand or because candles were added. At most once per frame. */
  onView: () => void;
  /** Instead of `onView`, when the chart got wider or narrower. */
  onResize: () => void;
  /** The pointer is on the candle that opened then, or left the chart. */
  onPoint: (openTime: number | null) => void;
  onRelease: () => void;
  /** The wheel, a drag or fingers on the chart, before the library acts on it. */
  onInput: () => void;
};

type CanvasRules = {
  timeframe: Timeframe;
  /** New candles push the older ones to the left. */
  isFollowingNewest: boolean;
  /** There are newer candles that aren't loaded yet, so moving has to stop at the last loaded one. */
  hasNewerCandles: boolean;
  priceDecimals: number;
};

/** The only file that knows `lightweight-charts` and how to work around it. It draws what it is told and loads nothing. */
export class ChartCanvas {
  private readonly timeScaleRules = new LocalTimeScale();
  private readonly chart: IChartApiBase<Time>;
  private readonly candleSeries: ISeriesApi<"Candlestick", Time>;
  private readonly volumeSeries: ISeriesApi<"Histogram", Time>;
  private readonly colors: { up: string; down: string };
  private readonly stopListening = new AbortController();
  private candles: readonly Candle[] = [];
  private rules: CanvasRules | null = null;
  private frame: number | null = null;
  private afterFrame: (() => void)[] = [];
  private outerWidth: number | null = null;
  private paneHeight: number | null = null;
  private isHeld = false;
  /** In candles: how much may be empty after the last loaded one, because too few were loaded to fill the screen. */
  private maxGapOnRight = 0;

  constructor(
    container: HTMLElement,
    private readonly events: CanvasEvents,
  ) {
    const styles = getComputedStyle(container);
    const color = (name: string) =>
      styles.getPropertyValue(`--color-${name}`).trim();
    this.colors = { up: color("target"), down: color("stop") };

    this.chart = createChartEx<Time, LocalTimeScale>(
      container,
      this.timeScaleRules,
      this.optionsWith(color, styles.fontFamily),
    );
    this.candleSeries = this.chart.addSeries(CandlestickSeries, {
      upColor: this.colors.up,
      downColor: this.colors.down,
      wickUpColor: this.colors.up,
      wickDownColor: this.colors.down,
      borderVisible: false,
    });
    this.volumeSeries = this.chart.addSeries(HistogramSeries, {
      priceScaleId: "volume",
      priceFormat: { type: "volume" },
      // Its label changes size while scrolling, and the whole chart with it.
      lastValueVisible: false,
      priceLineVisible: false,
    });
    this.chart
      .priceScale("volume")
      .applyOptions({ scaleMargins: { top: 1 - VOLUME_HEIGHT, bottom: 0 } });
    this.listen(container);
  }

  destroy(): void {
    this.stopListening.abort();
    if (this.frame !== null) {
      cancelAnimationFrame(this.frame);
    }
    this.chart.remove();
  }

  /** The width of the candles' part, without the price axis. */
  get width(): number {
    return this.chart.timeScale().width();
  }

  get candleWidth(): number {
    return this.chart.timeScale().options().barSpacing;
  }

  get isPointerDown(): boolean {
    return this.isHeld;
  }

  /** The library counts from the middle of the first candle to the middle of the last one, we from edge to edge. */
  get visibleRange(): VisibleRange | null {
    const range = this.chart.timeScale().getVisibleLogicalRange();
    return range && { from: range.from - 0.5, to: range.to + 0.5 };
  }

  /** Resolves once the library has moved to the last range it was given: until then, it forgets it if candles change. */
  settled(): Promise<void> {
    return this.frame === null
      ? Promise.resolve()
      : new Promise((resolve) => this.afterFrame.push(resolve));
  }

  /** Resolves once a move that was under way is on screen and reported. */
  async nextFrame(): Promise<void> {
    await new Promise(requestAnimationFrame);
    await this.settled();
  }

  applyRules(rules: CanvasRules): void {
    const oldRules = this.rules;
    this.rules = rules;
    this.timeScaleRules.timeframe = rules.timeframe;

    if (rules.timeframe !== oldRules?.timeframe) {
      const { minCandleWidth } = TIMEFRAME_RULES[rules.timeframe];
      this.chart.timeScale().applyOptions({ minBarSpacing: minCandleWidth });
    }
    if (rules.priceDecimals !== oldRules?.priceDecimals) {
      this.candleSeries.applyOptions({
        priceFormat: axisPriceFormat(rules.priceDecimals),
      });
    }
    if (rules.isFollowingNewest !== oldRules?.isFollowingNewest) {
      this.chart.timeScale().applyOptions({
        shiftVisibleRangeOnNewBar: rules.isFollowingNewest,
      });
    }
    this.updateEnds();
  }

  /** Draw something else: another coin, timeframe or time. */
  replaceCandles(candles: readonly Candle[], range: VisibleRange): void {
    this.chart.priceScale("right").applyOptions({ autoScale: true });
    this.leaveRoomForReadout();
    this.draw(candles);
    this.moveTo(range);
  }

  /** Add candles at one end. Never at both: that would move the view. */
  addCandles(candles: readonly Candle[]): void {
    this.draw(candles);
    this.reportViewAfterFrame();
  }

  /** The same candles, except that the newest `changedCount` are new or have other values. */
  updateNewest(candles: readonly Candle[], changedCount: number): void {
    const oldNewest = this.candles.at(-1);
    const addedCount = candles.length - this.candles.length;
    // The library only takes a newer candle, or another version of its newest one.
    const isAtTheEnd =
      changedCount <= addedCount ||
      (changedCount === addedCount + 1 &&
        candles.at(-changedCount)?.openTime === oldNewest?.openTime);
    if (!isAtTheEnd || changedCount > MAX_SINGLE_UPDATES) {
      this.addCandles(candles);
      return;
    }

    this.candles = candles;
    for (const candle of candles.slice(candles.length - changedCount)) {
      this.candleSeries.update(barFrom(candle));
      this.volumeSeries.update(this.volumeBarFrom(candle));
    }
    if (addedCount > 0) {
      this.reportViewAfterFrame();
    }
  }

  /** Keep only part of the candles. The ones on screen stay where they are. */
  dropCandles(
    keptCandles: readonly Candle[],
    droppedAtStartCount: number,
  ): void {
    const range = this.visibleRange;
    this.draw(keptCandles);
    if (range) {
      this.moveTo({
        from: range.from - droppedAtStartCount,
        to: range.to - droppedAtStartCount,
      });
    }
  }

  moveTo({ from, to }: VisibleRange): void {
    this.chart
      .timeScale()
      .setVisibleLogicalRange({ from: from + 0.5, to: to - 0.5 });
    this.reportViewAfterFrame();
  }

  /** Positive goes to newer candles. */
  scrollBy(candleCount: number): void {
    const pixels = candleCount * this.candleWidth;
    this.turnWheel({ deltaX: pixels / PIXELS_PER_WHEEL_LINE });
  }

  /** As far as one notch of the wheel. */
  zoomOneStep(direction: "in" | "out", fixedEdge: "left" | "right"): void {
    const { left } = this.chart.chartElement().getBoundingClientRect();
    const edge = fixedEdge === "left" ? left : left + this.width;
    const lines =
      direction === "in"
        ? -WHEEL_LINES_PER_ZOOM_STEP
        : WHEEL_LINES_PER_ZOOM_STEP;
    this.turnWheel({ deltaY: lines, clientX: edge });
  }

  /**
   * The library's own methods for this wait for the next frame. If older candles are added before it, the chart ends up
   * a whole block away. The wheel moves the chart at once, and everything that handles the real one handles this too.
   */
  private turnWheel(turn: WheelEventInit): void {
    const wheelEvent = new WheelEvent("wheel", {
      ...turn,
      // Pixels would count differently in Chrome on Windows.
      deltaMode: WheelEvent.DOM_DELTA_LINE,
      bubbles: true,
      cancelable: true,
    });
    this.chart.chartElement().dispatchEvent(wheelEvent);
  }

  private optionsWith(
    color: (name: string) => string,
    fontFamily: string,
  ): DeepPartial<TimeChartOptions> {
    const crosshairLine = {
      color: color("edge"),
      labelBackgroundColor: color("raised"),
    };
    return {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: color("page") },
        textColor: color("soft"),
        fontFamily,
        fontSize: 12,
        // The licence allows this because the coin list has TradingView's notice and link.
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: color("panel") },
        horzLines: { color: color("panel") },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: crosshairLine,
        horzLine: crosshairLine,
      },
      rightPriceScale: { borderColor: color("line") },
      timeScale: {
        borderColor: color("line"),
        timeVisible: true,
        fixLeftEdge: true,
        maxBarSpacing: MAX_CANDLE_WIDTH,
        tickMarkFormatter: (time: Time, markType: TickMarkType) =>
          formatTimeMark(msFrom(time), markType, this.timeScaleRules.timeframe),
      },
      localization: {
        timeFormatter: (time: Time) =>
          formatCandleTime(msFrom(time), this.timeScaleRules.timeframe),
      },
      // Resetting the time axis would jump to the newest loaded candle, which can be years old.
      handleScale: { axisDoubleClickReset: { time: false, price: true } },
    };
  }

  private leaveRoomForReadout(): void {
    const { height } = this.chart.paneSize();
    if (height === this.paneHeight) {
      return;
    }

    this.paneHeight = height;
    this.chart.priceScale("right").applyOptions({
      scaleMargins: {
        top: Math.min(READOUT_HEIGHT / height, MAX_READOUT_SHARE),
        bottom: VOLUME_HEIGHT + FREE_STRIP_HEIGHT,
      },
    });
  }

  private draw(candles: readonly Candle[]): void {
    this.candles = candles;
    this.candleSeries.setData(candles.map(barFrom));
    this.volumeSeries.setData(
      candles.map((candle) => this.volumeBarFrom(candle)),
    );
  }

  private volumeBarFrom(candle: Candle) {
    const color =
      candle.close >= candle.open ? this.colors.up : this.colors.down;
    return {
      time: timeFrom(candle),
      value: candle.volume / VOLUME_UNIT,
      color: `${color}${FAINT}`,
    };
  }

  /**
   * Close both ends, so nobody drags into an empty area, but the right one only while newer candles aren't loaded. The last price's line
   * and label only show together with the newest candle: the label is always the price of the last candle on screen.
   */
  private updateEnds(): void {
    const range = this.visibleRange;
    if (!this.rules || !range) {
      return;
    }

    const { timeframe, hasNewerCandles } = this.rules;
    const { minCandleWidth } = TIMEFRAME_RULES[timeframe];
    const isNearlySmallest =
      this.candleWidth < minCandleWidth * NEARLY_SMALLEST;
    if (hasNewerCandles) {
      this.limitGapOnRight(range);
    }

    const areAllOnScreen = range.to - range.from >= this.candles.length;
    let isLeftClosed = true;
    // Closed beside a gap, it would pull the whole chart back. With all candles on screen, nobody could zoom out.
    let isRightClosed =
      hasNewerCandles && !areAllOnScreen && this.maxGapOnRight === 0;
    if (isRightClosed && isNearlySmallest) {
      // Only the nearer end.
      isRightClosed = this.candles.length - range.to < range.from;
      isLeftClosed = !isRightClosed;
    }

    const { fixLeftEdge, fixRightEdge } = this.chart.timeScale().options();
    if (fixLeftEdge !== isLeftClosed || fixRightEdge !== isRightClosed) {
      this.chart.timeScale().applyOptions({
        fixLeftEdge: isLeftClosed,
        fixRightEdge: isRightClosed,
      });
    }
    const isNewestVisible =
      !hasNewerCandles && range.to >= this.candles.length - 1;
    if (this.candleSeries.options().lastValueVisible !== isNewestVisible) {
      this.candleSeries.applyOptions({
        lastValueVisible: isNewestVisible,
        priceLineVisible: isNewestVisible,
      });
    }
  }

  /** Older candles don't fill the gap, newer ones do. Nobody can make it wider by scrolling. */
  private limitGapOnRight({ from, to }: VisibleRange): void {
    const gap = Math.max(0, to - (this.candles.length - 0.5));
    const candlesMissing = to - from - this.candles.length;
    this.maxGapOnRight = Math.max(
      candlesMissing,
      Math.min(gap, this.maxGapOnRight),
    );

    if (gap > this.maxGapOnRight) {
      this.chart.timeScale().applyOptions({ rightOffset: this.maxGapOnRight });
    }
  }

  private listen(container: HTMLElement): void {
    const { signal } = this.stopListening;
    const hold = () => {
      this.isHeld = true;
    };
    const release = () => {
      this.isHeld = false;
      this.events.onRelease();
    };
    const releasePointer = ({ pointerType }: PointerEvent) => {
      // Each finger has a pointer of its own, so for touches the last finger counts, below.
      if (pointerType !== "touch") {
        release();
      }
    };
    const releaseTouch = ({ touches }: TouchEvent) => {
      // After a pinch, one finger can still be down.
      if (touches.length === 0) {
        release();
      }
    };
    const { onInput } = this.events;
    const dragged = () => {
      if (this.isHeld) {
        onInput();
      }
    };
    const beforeLibrary = { capture: true, passive: true, signal };
    container.addEventListener("wheel", onInput, beforeLibrary);
    container.addEventListener("touchmove", onInput, beforeLibrary);
    // A drag goes on outside the chart.
    window.addEventListener("pointermove", dragged, beforeLibrary);
    container.addEventListener("pointerdown", hold, { capture: true, signal });
    // A touch that scrolls ends in `pointercancel`, with the finger still down, so touches have events of their own.
    container.addEventListener("touchstart", hold, {
      capture: true,
      passive: true,
      signal,
    });
    window.addEventListener("pointerup", releasePointer, { signal });
    window.addEventListener("pointercancel", releasePointer, { signal });
    window.addEventListener("touchend", releaseTouch, { signal });
    window.addEventListener("touchcancel", releaseTouch, { signal });

    // The library reports a new width, but not a new height.
    const resizeObserver = new ResizeObserver(() =>
      this.reportViewAfterFrame(),
    );
    resizeObserver.observe(container);
    signal.addEventListener("abort", () => resizeObserver.disconnect());

    this.chart
      .timeScale()
      .subscribeVisibleLogicalRangeChange((range: LogicalRange | null) => {
        if (range) {
          this.updateEnds();
          this.reportViewAfterFrame();
        }
      });
    this.chart.subscribeCrosshairMove(({ time }) =>
      this.events.onPoint(time === undefined ? null : msFrom(time)),
    );
  }

  /** Asked for again on every change, so it always runs after the library's own frame. */
  private reportViewAfterFrame(): void {
    if (this.frame !== null) {
      cancelAnimationFrame(this.frame);
    }
    this.frame = requestAnimationFrame(() => {
      this.frame = null;
      const waiting = this.afterFrame;
      this.afterFrame = [];
      for (const resolve of waiting) {
        resolve();
      }
      this.updateEnds();
      this.leaveRoomForReadout();
      if (this.isResized()) {
        this.events.onResize();
      } else {
        this.events.onView();
      }
    });
  }

  /** Since the last time it was asked. A wider price axis doesn't count: that comes with scrolling. */
  private isResized(): boolean {
    const earlierWidth = this.outerWidth;
    this.outerWidth =
      this.chart.paneSize().width + this.chart.priceScale("right").width();
    return earlierWidth !== null && earlierWidth !== this.outerWidth;
  }
}

function barFrom(candle: Candle) {
  const { open, high, low, close } = candle;
  return { time: timeFrom(candle), open, high, low, close };
}

function timeFrom({ openTime }: Candle): UTCTimestamp {
  return (openTime / SECOND_MS) as UTCTimestamp;
}

/** We only ever give the library timestamps, so it only gives timestamps back. */
function msFrom(time: Time): number {
  return Number(time) * SECOND_MS;
}
