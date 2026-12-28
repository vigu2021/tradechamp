import type { QueryClient } from "@tanstack/react-query";

import {
  type CandleRun,
  candlesFrom,
} from "@/features/market-data/chart/candle-blocks";
import {
  type CanvasEvents,
  type ChartCanvas,
  MAX_CANDLE_WIDTH,
  type VisibleRange,
} from "@/features/market-data/chart/chart-canvas";
import {
  type CandlesChange,
  LoadedCandles,
  type LoadedView,
} from "@/features/market-data/chart/loaded-candles";
import {
  decimalsIn,
  mostDecimalsIn,
} from "@/features/market-data/chart/price-format";
import { TIMEFRAME_RULES } from "@/features/market-data/timeframes";
import type { Candle, History, Instrument } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

export type ChartView = {
  instrument: Instrument;
  timeframe: Timeframe;
  /** Null follows the newest candles. */
  leftEdgeTime: number | null;
  /** Only decides how much is shown at first. */
  rightEdgeTime?: number | null;
  /** For "Go to": the time goes at the left edge even if that leaves most of the screen empty. */
  canLeaveSpace?: boolean;
  /** For "Reset chart": candles as wide as when the page opened, not as they are now. */
  hasNormalZoom?: boolean;
};

export type ChartSnapshot = {
  status: "loading" | "ready" | "failed";
  error: unknown;
  /** The one pointed at or chosen with the arrow keys, or else the last one on screen. */
  candleToRead: Candle | null;
  /** The timeframe of the candles on screen: while another one loads, still the old one. Null before the first ones. */
  drawnTimeframe: Timeframe | null;
  isLoadingMoreFailed: boolean;
  isUpdatingFailed: boolean;
  isNewestVisible: boolean;
  isOldestVisible: boolean;
  /** Only changes once the chart stands still. */
  restingLeftEdgeTime: number | null;
  priceDecimals: number;
};

/** Everything `CandleChart` uses of the canvas, so tests can give it another one. */
export type CandleCanvas = Pick<ChartCanvas, keyof ChartCanvas>;

const NORMAL_CANDLE_WIDTH = 8;
const SPACE_AFTER_NEWEST = 5;
const REST_MS = 150;
/** Another picture can have a wider price axis, and drawing it again to fit can change the axis once more. */
const MAX_FITS = 3;
const ZOOM_STEP = 1.25;

export const EMPTY_SNAPSHOT: ChartSnapshot = {
  status: "loading",
  error: null,
  candleToRead: null,
  drawnTimeframe: null,
  isLoadingMoreFailed: false,
  isUpdatingFailed: false,
  isNewestVisible: true,
  isOldestVisible: false,
  restingLeftEdgeTime: null,
  priceDecimals: 0,
};

/** How much to show: candles of this width, or this many of them. */
type Zoom = { candleWidth: number } | { candleCount: number };

/** The chart was just told to go somewhere, and hasn't drawn it yet. */
type Placing = { zoom: Zoom; plotWidth: number; fitsLeft: number };

/** Where the library put the chart, which isn't always exactly where it was told to go. */
type Landing = { leftTime: number; spaceAfterNewest: number };

/** What the chart shows: which coin, timeframe and place, and the candle to read. `LoadedCandles` gets the candles. */
export class CandleChart {
  private readonly canvas: CandleCanvas;
  private readonly loaded: LoadedCandles;
  private readonly listeners = new Set<() => void>();
  private snapshot = EMPTY_SNAPSHOT;

  private leftEdgeTime: number | null = null;
  /** Too few candles come after the left edge's time, so the newest ones are on screen until the chart is moved. */
  private isFilledWithOlder = false;
  private placing: Placing | null = null;
  /** Anywhere else, the chart was moved by hand. */
  private landing: Landing | null = null;
  private pointedTime: number | null = null;
  private keyboardTime: number | null = null;

  /** Only the latest `show` may still change anything once its answer arrives. */
  private latestShowNumber = 0;
  private failedView: ChartView | null = null;
  private restTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    openCanvas: (events: CanvasEvents) => CandleCanvas,
    queryClient: QueryClient,
  ) {
    this.canvas = openCanvas({
      onView: () => this.onView(),
      onResize: () => this.onResize(),
      onPoint: (openTime) => this.onPoint(openTime),
      onRelease: () => this.startRestTimer(),
    });
    this.loaded = new LoadedCandles(queryClient, () => this.canvas.settled(), {
      onChange: (change) => this.draw(change),
      onSideFailed: () => this.publishView(),
    });
  }

  destroy(): void {
    this.latestShowNumber += 1;
    this.loaded.startOver(null);
    clearTimeout(this.restTimer);
    this.canvas.destroy();
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly getSnapshot = (): ChartSnapshot => this.snapshot;

  /** The time at the left edge right now, even while the chart is moving. Null follows the newest candles. */
  get currentLeftEdgeTime(): number | null {
    return this.leftEdgeTime;
  }

  /** What the chart is on, or null for a coin without candles. */
  get shownView(): ChartView | null {
    return this.view && { ...this.view, leftEdgeTime: this.leftEdgeTime };
  }

  /** The first candle on screen, also while following the newest. */
  get firstVisibleTime(): number | null {
    const { visibleRange } = this.canvas;
    return visibleRange
      ? (this.candles[firstIndexIn(visibleRange)]?.openTime ?? null)
      : null;
  }

  get width(): number {
    return this.canvas.width;
  }

  /** Does nothing if the chart already shows it. The latest call wins. */
  async show(view: ChartView): Promise<void> {
    const isShownAlready =
      this.view?.instrument.id === view.instrument.id &&
      this.view.timeframe === view.timeframe &&
      this.leftEdgeTime ===
        insideHistory(view.leftEdgeTime, this.view.history) &&
      !view.rightEdgeTime &&
      !(view.canLeaveSpace && this.isFilledWithOlder) &&
      !view.hasNormalZoom &&
      this.failedView === null;
    if (!isShownAlready) {
      await this.start(view);
    }
  }

  /** A newer minute was saved: load what the chart doesn't have yet, if it is near the newest candles. */
  async refresh(instrument: Instrument): Promise<void> {
    const { view } = this;
    const { history } = instrument;
    if (view?.instrument.id !== instrument.id || !history) {
      return;
    }

    this.loaded.view = { ...view, instrument, history };
    const { isBehind } = this.loaded;
    if (isBehind === null) {
      return;
    }
    if (isBehind) {
      await this.update();
    } else {
      this.publish({ isUpdatingFailed: false });
    }
  }

  async tryAgain(): Promise<void> {
    if (this.failedView) {
      await this.start(this.failedView);
      return;
    }

    this.loaded.forgetFailures();
    this.publishView();
    this.loadAhead();
  }

  /** Returns whether the chart uses this key. */
  handleKey(key: string): boolean {
    const actions: Record<string, () => void> = {
      ArrowLeft: () => this.pointAtNeighbour(-1),
      ArrowRight: () => this.pointAtNeighbour(1),
      PageUp: () => this.moveByScreens(-1),
      PageDown: () => this.moveByScreens(1),
      Home: () => this.showEnd("oldest"),
      End: () => this.showEnd("newest"),
      "+": () => this.zoom(1 / ZOOM_STEP),
      "=": () => this.zoom(1 / ZOOM_STEP),
      "-": () => this.zoom(ZOOM_STEP),
    };
    const act = Object.hasOwn(actions, key) ? actions[key] : undefined;
    act?.();
    return act !== undefined;
  }

  private async start(chartView: ChartView): Promise<void> {
    const { instrument, timeframe } = chartView;
    const { history } = instrument;
    const isOtherInstrument = this.view?.instrument.id !== instrument.id;

    this.latestShowNumber += 1;
    const showNumber = this.latestShowNumber;
    this.loaded.startOver(history && { instrument, timeframe, history });
    this.failedView = null;
    this.placing = null;
    this.isFilledWithOlder = false;
    this.pointedTime = null;
    this.clearKeyboardPoint();
    clearTimeout(this.restTimer);
    if (!history) {
      this.leftEdgeTime = null;
      this.publish(EMPTY_SNAPSHOT);
      return;
    }

    const view = { instrument, timeframe, history };
    const leftEdgeTime = insideHistory(chartView.leftEdgeTime, history);
    this.leftEdgeTime = leftEdgeTime;
    if (isOtherInstrument) {
      // The old picture stays until the new one is there, but its values aren't this coin's.
      this.publish({
        candleToRead: null,
        priceDecimals: decimalsIn(instrument.lastPrice ?? ""),
      });
    }
    this.publish({
      status: "loading",
      isLoadingMoreFailed: false,
      isUpdatingFailed: false,
      restingLeftEdgeTime: leftEdgeTime,
    });

    const zoom = this.zoomFor(chartView, leftEdgeTime);
    const candleCount = this.candleCountFor(zoom);
    let isFilledWithOlder = false;
    let run: CandleRun;
    try {
      run = await this.loaded.loadPicture(view, leftEdgeTime, candleCount);
      const isMostlyEmpty =
        leftEdgeTime !== null &&
        candlesFrom(run, leftEdgeTime, timeframe) < candleCount / 2;
      isFilledWithOlder = isMostlyEmpty && !chartView.canLeaveSpace;
      if (isFilledWithOlder && showNumber === this.latestShowNumber) {
        run = await this.loaded.loadPicture(view, null, candleCount);
      }
    } catch (error) {
      if (showNumber === this.latestShowNumber) {
        this.failedView = chartView;
        this.publish({ status: "failed", error });
      }
      return;
    }
    if (showNumber !== this.latestShowNumber) {
      return;
    }

    this.isFilledWithOlder = isFilledWithOlder;
    this.drawPicture(run, zoom);
    // Not before the new candles are on screen, or the old values would show as the new chart's.
    await this.canvas.settled();
    if (showNumber === this.latestShowNumber) {
      this.publish({ status: "ready", error: null });
    }
  }

  private drawPicture(run: CandleRun, zoom: Zoom): void {
    this.loaded.replace(run);
    this.prepareCanvas(this.candles);
    this.canvas.replaceCandles(this.candles, this.startPlacing(zoom));
  }

  /** Puts the chart where it belongs. Nobody moved it, so the remembered time stays. */
  private place(zoom: Zoom, fitsLeft = MAX_FITS): void {
    this.canvas.moveTo(this.startPlacing(zoom, fitsLeft));
  }

  private startPlacing(zoom: Zoom, fitsLeft = MAX_FITS): VisibleRange {
    this.placing = { zoom, plotWidth: this.canvas.width, fitsLeft };
    return this.rangeToShow(this.candleCountFor(zoom));
  }

  private finishPlacing({ zoom, plotWidth, fitsLeft }: Placing): void {
    this.placing = null;
    if (this.canvas.width !== plotWidth && fitsLeft > 0) {
      this.place(zoom, fitsLeft - 1);
    } else {
      this.landing = this.currentLanding();
    }
  }

  private moveByHand(range: VisibleRange): void {
    this.placing = null;
    this.canvas.moveTo(range);
  }

  /** The next `refresh` tries again if it fails. */
  private async update(): Promise<void> {
    const showNumber = this.latestShowNumber;
    let outcome = await this.loaded.loadNewest(this.snapshot.isNewestVisible);
    if (showNumber !== this.latestShowNumber) {
      return;
    }
    if (outcome === "too many") {
      outcome = await this.replaceWithNewest();
    }
    if (showNumber === this.latestShowNumber) {
      this.publish({ isUpdatingFailed: outcome === "failed" });
      this.loadAhead();
    }
  }

  /** Draws the newest part again. Until it is there, the old picture stays. */
  private async replaceWithNewest(): Promise<"done" | "failed"> {
    const { leftEdgeTime } = this;
    const run = await this.loaded.loadReplacement(
      this.isFollowingNewest ? null : leftEdgeTime,
      this.candlesOnScreen,
    );
    if (run === "failed") {
      return "failed";
    }
    // If the chart was moved in the meantime, the next update looks again at what is on screen.
    if (run !== "too late" && this.leftEdgeTime === leftEdgeTime) {
      // Older blocks still on their way belong to the run this one replaces.
      this.loaded.startOver(this.view);
      this.drawPicture(run, this.currentZoom);
    }
    return "done";
  }

  /** Candles as wide as they are now, or the chosen period. */
  private zoomFor(
    { rightEdgeTime, timeframe, hasNormalZoom }: ChartView,
    leftEdgeTime: number | null,
  ): Zoom {
    if (leftEdgeTime !== null && rightEdgeTime) {
      const { lengthMs } = TIMEFRAME_RULES[timeframe];
      return { candleCount: (rightEdgeTime - leftEdgeTime) / lengthMs };
    }
    const isFirstView = this.candles.length === 0;
    return isFirstView || hasNormalZoom
      ? { candleWidth: NORMAL_CANDLE_WIDTH }
      : this.currentZoom;
  }

  private get currentZoom(): Zoom {
    return this.placing?.zoom ?? { candleWidth: this.canvas.candleWidth };
  }

  /** How many candles fit on screen with this zoom, within the timeframe's limits. */
  private candleCountFor(zoom: Zoom): number {
    const { width } = this.canvas;
    const { minCandleWidth } = TIMEFRAME_RULES[this.view?.timeframe ?? "1h"];
    const wantedCandles =
      "candleCount" in zoom ? zoom.candleCount : width / zoom.candleWidth;
    return clamp(
      wantedCandles,
      width / MAX_CANDLE_WIDTH,
      width / minCandleWidth,
    );
  }

  /** Where the chart belongs until it is moved: the remembered time at the left, or the newest candles at the right. */
  private rangeToShow(candleCount: number): VisibleRange {
    if (this.leftEdgeTime !== null && !this.isFilledWithOlder) {
      const from = this.loaded.indexHolding(this.leftEdgeTime) - 0.5;
      return { from, to: from + candleCount };
    }
    // With wide candles on a phone, all of the space would push the candles off the screen.
    const space = Math.min(SPACE_AFTER_NEWEST, candleCount / 4);
    const newestTo = this.candles.length - 1 + space;
    // A young coin's candles start at the left.
    const from = Math.max(-0.5, newestTo - candleCount);
    return { from, to: from + candleCount };
  }

  private get candlesOnScreen(): number {
    return this.canvas.width / this.canvas.candleWidth;
  }

  /** The library keeps the right edge where it was, but the place to keep is the left one. */
  private onResize(): void {
    if (this.loaded.isDrawn && this.leftEdgeTime !== null) {
      this.place(this.currentZoom);
    } else {
      this.onView();
    }
  }

  private onView(): void {
    if (this.placing) {
      this.finishPlacing(this.placing);
    } else {
      this.rememberLeftEdge();
    }
    this.publishView();
    this.loadAhead();
    this.startRestTimer();
  }

  /** Keeps the remembered time until the chart is moved, so switching there and back is exact. */
  private rememberLeftEdge(): void {
    const { visibleRange } = this.canvas;
    const landing = this.currentLanding();
    if (!this.loaded.isDrawn || !visibleRange || !landing) {
      return;
    }
    if (this.leftEdgeTime !== null && !this.isMovedTo(landing)) {
      return;
    }

    this.isFilledWithOlder = false;
    this.leftEdgeTime = this.isNewestVisible(visibleRange)
      ? null
      : landing.leftTime;
    this.landing = landing;
    this.applyCanvasRules();
  }

  private isMovedTo({ leftTime, spaceAfterNewest }: Landing): boolean {
    if (!this.landing) {
      return true;
    }
    const movedCandles = this.isFilledWithOlder
      ? spaceAfterNewest - this.landing.spaceAfterNewest
      : this.loaded.indexHolding(leftTime) -
        this.loaded.indexHolding(this.landing.leftTime);
    // The library rounds to whole pixels, which can hold two of the thinnest daily candles.
    return Math.abs(movedCandles) * this.canvas.candleWidth > 1;
  }

  private currentLanding(): Landing | null {
    const { visibleRange } = this.canvas;
    const leftCandle = visibleRange && this.candles[firstIndexIn(visibleRange)];
    return leftCandle
      ? {
          leftTime: leftCandle.openTime,
          spaceAfterNewest: visibleRange.to - this.candles.length,
        }
      : null;
  }

  private loadAhead(): void {
    const { visibleRange } = this.canvas;
    if (visibleRange) {
      this.loaded.loadAhead(visibleRange);
    }
  }

  private draw(change: CandlesChange): void {
    switch (change.kind) {
      case "added":
        this.prepareCanvas(change.newCandles);
        this.canvas.addCandles(this.candles);
        break;
      case "updated":
        this.drawNewest(change.newCandles);
        break;
      case "dropped":
        this.applyCanvasRules();
        this.canvas.dropCandles(this.candles, change.droppedAtStartCount);
        break;
    }
  }

  private drawNewest(newCandles: readonly Candle[]): void {
    const { visibleRange } = this.canvas;
    // Only "Go to" and a filled screen remember a time while the newest candle is on screen.
    const isAtPlace =
      this.leftEdgeTime !== null && this.snapshot.isNewestVisible;
    // A young coin's candles stay at the left until they fill the screen.
    const isAllOnScreen =
      this.isFollowingNewest &&
      this.loaded.hasOldest &&
      visibleRange !== null &&
      visibleRange.from <= 0;

    this.prepareCanvas(newCandles);
    this.canvas.updateNewest(this.candles, newCandles.length);
    if (isAtPlace || isAllOnScreen) {
      this.place(this.currentZoom);
    }
  }

  private prepareCanvas(newCandles: readonly Candle[]): void {
    this.publish({
      priceDecimals: Math.max(
        this.snapshot.priceDecimals,
        mostDecimalsIn(newCandles),
      ),
    });
    this.applyCanvasRules();
  }

  private applyCanvasRules(): void {
    const { view } = this;
    if (!view || !this.loaded.isDrawn) {
      return;
    }

    this.canvas.applyRules({
      timeframe: view.timeframe,
      isFollowingNewest: this.isFollowingNewest,
      hasNewerCandles: !this.loaded.hasNewest,
      priceDecimals: this.snapshot.priceDecimals,
    });
  }

  private startRestTimer(): void {
    clearTimeout(this.restTimer);
    this.restTimer = setTimeout(() => this.onRest(), REST_MS);
  }

  private onRest(): void {
    const { isPointerDown, visibleRange } = this.canvas;
    if (isPointerDown || !visibleRange || !this.loaded.isDrawn) {
      return;
    }

    this.loaded.dropFarBlocks(visibleRange);
    this.publish({ restingLeftEdgeTime: this.leftEdgeTime });
  }

  private onPoint(openTime: number | null): void {
    this.pointedTime = openTime;
    this.keyboardTime = null;
    this.publishView();
  }

  private clearKeyboardPoint(): void {
    if (this.keyboardTime !== null) {
      this.keyboardTime = null;
      this.canvas.pointAt(null);
    }
  }

  private pointAtNeighbour(step: -1 | 1): void {
    const { visibleRange } = this.canvas;
    const startCandle = this.snapshot.candleToRead;
    if (!this.loaded.isDrawn || !visibleRange || !startCandle) {
      return;
    }

    const index = clamp(
      this.loaded.indexHolding(startCandle.openTime) + step,
      0,
      this.candles.length - 1,
    );
    const candle = this.candles[index];
    if (!candle) {
      return;
    }

    const stepsOffScreen =
      Math.min(0, index - 0.5 - visibleRange.from) +
      Math.max(0, index + 0.5 - visibleRange.to);
    if (stepsOffScreen !== 0) {
      this.moveByHand(shifted(visibleRange, stepsOffScreen));
    }
    this.pointedTime = null;
    this.keyboardTime = candle.openTime;
    this.publishView();
    void this.canvas.settled().then(() => {
      if (this.keyboardTime === candle.openTime) {
        this.canvas.pointAt(candle);
      }
    });
  }

  private moveByScreens(screens: number): void {
    const { visibleRange } = this.canvas;
    if (!this.loaded.isDrawn || !visibleRange) {
      return;
    }

    this.clearKeyboardPoint();
    const screen = visibleRange.to - visibleRange.from;
    const step = clamp(
      screens * screen,
      -0.5 - visibleRange.from,
      Math.max(0, this.candles.length - 0.5 - visibleRange.to),
    );
    this.moveByHand(shifted(visibleRange, step));
  }

  private zoom(factor: number): void {
    const { view } = this;
    const { visibleRange, width } = this.canvas;
    if (!view || !this.loaded.isDrawn || !visibleRange) {
      return;
    }

    const { minCandleWidth } = TIMEFRAME_RULES[view.timeframe];
    const screen = visibleRange.to - visibleRange.from;
    const newScreen = clamp(
      screen * factor,
      width / MAX_CANDLE_WIDTH,
      width / minCandleWidth,
    );
    if (this.isFilledWithOlder) {
      this.place({ candleCount: newScreen });
      return;
    }
    // Following the newest, that end stays. Otherwise the middle does.
    const share = this.isFollowingNewest ? 1 : 0.5;
    const from = visibleRange.from + (screen - newScreen) * share;
    this.moveByHand({ from, to: from + newScreen });
  }

  private showEnd(end: "oldest" | "newest"): void {
    const { view } = this;
    if (!view) {
      return;
    }

    const leftEdgeTime = end === "oldest" ? view.history.oldestOpenTime : null;
    void this.start({ ...view, leftEdgeTime });
  }

  private publishView(): void {
    const { visibleRange } = this.canvas;
    const { isAnySideFailed } = this.loaded;
    if (!this.loaded.isDrawn || !visibleRange) {
      this.publish({ isLoadingMoreFailed: isAnySideFailed });
      return;
    }

    const lastVisibleIndex = clamp(
      Math.floor(visibleRange.to),
      0,
      this.candles.length - 1,
    );
    const chosenTime = this.keyboardTime ?? this.pointedTime;
    const chosenIndex =
      chosenTime === null
        ? lastVisibleIndex
        : this.loaded.indexHolding(chosenTime);
    const isChosenVisible =
      chosenIndex > visibleRange.from - 0.5 && chosenIndex <= lastVisibleIndex;
    this.publish({
      candleToRead:
        this.candles[isChosenVisible ? chosenIndex : lastVisibleIndex] ?? null,
      drawnTimeframe: this.view?.timeframe ?? null,
      isLoadingMoreFailed: isAnySideFailed,
      isNewestVisible: this.isNewestVisible(visibleRange),
      isOldestVisible: this.loaded.hasOldest && visibleRange.from <= 0.5,
    });
  }

  private get isFollowingNewest(): boolean {
    return this.leftEdgeTime === null || this.isFilledWithOlder;
  }

  private isNewestVisible({ to }: VisibleRange): boolean {
    return this.loaded.hasNewest && to >= this.candles.length - 1;
  }

  private get view(): LoadedView | null {
    return this.loaded.view;
  }

  private get candles(): readonly Candle[] {
    return this.loaded.candles;
  }

  private publish(changes: Partial<ChartSnapshot>): void {
    const next = { ...this.snapshot, ...changes };
    const keys = Object.keys(changes) as (keyof ChartSnapshot)[];
    if (keys.every((key) => next[key] === this.snapshot[key])) {
      return;
    }

    this.snapshot = next;
    for (const listener of this.listeners) {
      listener();
    }
  }
}

/** Null, for the newest candles, if the time is past them. */
function insideHistory(time: number | null, history: History): number | null {
  if (time === null || time > history.newestOpenTime) {
    return null;
  }
  return Math.max(time, history.oldestOpenTime);
}

function firstIndexIn({ from }: VisibleRange): number {
  return Math.max(0, Math.round(from + 0.5));
}

function shifted({ from, to }: VisibleRange, step: number): VisibleRange {
  return { from: from + step, to: to + step };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
