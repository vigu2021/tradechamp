import type { QueryClient } from "@tanstack/react-query";
import type {
  CanvasEvents,
  ChartCanvas,
  VisibleRange,
} from "@/features/chart/engine/canvas/chart-canvas";
import { ChartPlace } from "@/features/chart/engine/canvas/chart-place";
import type { LiveStatus } from "@/features/chart/engine/live/live-candles";
import {
  type LivePrice,
  LivePrices,
} from "@/features/chart/engine/live/live-prices";
import {
  type CandleRun,
  candlesFrom,
} from "@/features/chart/engine/saved/candle-blocks";
import {
  type CandlesChange,
  LoadedCandles,
  type LoadedView,
  type NewestChange,
} from "@/features/chart/engine/saved/loaded-candles";
import { decimalsIn, mostDecimalsIn } from "@/features/chart/price-format";
import type { Candle, Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";
import { clamp } from "@/lib/clamp";

export type ChartView = {
  instrument: Instrument;
  timeframe: Timeframe;
  /** Null follows the newest candles. */
  leftEdgeTime: number | null;
  /** For "Go to": the time goes at the left edge even if that leaves most of the screen empty. */
  canLeaveSpace?: boolean;
  /** For "Reset chart": candles as wide as when the page opened, not as they are now. */
  hasNormalZoom?: boolean;
};

export type ChartSnapshot = {
  status: "loading" | "ready" | "failed";
  chartError: unknown;
  /** The one pointed at, or else the last one on screen. */
  candleToRead: Candle | null;
  /** The timeframe of the candles on screen: while another one loads, still the old one. Null before the first ones. */
  drawnTimeframe: Timeframe | null;
  isLoadingMoreFailed: boolean;
  isUpdatingFailed: boolean;
  /** "off" for a coin that Binance or our watchlist no longer has, or one without candles. */
  liveStatus: LiveStatus | "off";
  livePrice: LivePrice | null;
  isNewestVisible: boolean;
  isOldestVisible: boolean;
  priceDecimals: number;
};

/** Everything `CandleChart` uses of the canvas, so tests can give it another one. */
export type CandleCanvas = Pick<ChartCanvas, keyof ChartCanvas>;

const NORMAL_CANDLE_WIDTH = 8;
const REST_MS = 150;
/** The library rounds to whole pixels, so the chart is rarely exactly where it belongs. */
const ROUNDING_CANDLES = 0.5;

export const EMPTY_SNAPSHOT: ChartSnapshot = {
  status: "loading",
  chartError: null,
  candleToRead: null,
  drawnTimeframe: null,
  isLoadingMoreFailed: false,
  isUpdatingFailed: false,
  liveStatus: "off",
  livePrice: null,
  isNewestVisible: true,
  isOldestVisible: false,
  priceDecimals: 0,
};

/**
 * What the chart shows: which coin and timeframe, and the candle to read. `LoadedCandles` gets the candles, `LivePrices`
 * the live ones, and `ChartPlace` knows which part of them to show.
 */
export class CandleChart {
  private readonly canvas: CandleCanvas;
  private readonly loaded: LoadedCandles;
  private readonly place: ChartPlace;
  private readonly livePrices: LivePrices;
  private readonly listeners = new Set<() => void>();
  private snapshot = EMPTY_SNAPSHOT;

  private pointedTime: number | null = null;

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
      onInput: () => {
        this.place.startMoveByHand();
        this.startRestTimer();
      },
    });
    this.loaded = new LoadedCandles(queryClient, () => this.canvas.settled(), {
      onChange: (change) => this.draw(change),
      onSideFailed: () => this.publishView(),
    });
    this.place = new ChartPlace(this.canvas, this.loaded);
    this.livePrices = new LivePrices(this.loaded, this.place, (change) =>
      this.publish(change),
    );
  }

  destroy(): void {
    this.latestShowNumber += 1;
    this.livePrices.close();
    this.loaded.startOver(null);
    this.stopRestTimer();
    this.canvas.destroy();
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly getSnapshot = (): ChartSnapshot => this.snapshot;

  /** The time at the left edge right now, even while the chart is moving. Null follows the newest candles. */
  get currentLeftEdgeTime(): number | null {
    return this.place.leftEdgeTime;
  }

  /** The first candle on screen, also while following the newest. */
  get firstVisibleTime(): number | null {
    return this.place.firstVisibleTime;
  }

  /**
   * Does nothing if the chart already shows it, or failed to: `tryAgain` is for that. "Go to" and "Reset chart" always
   * start over. The latest call wins.
   */
  async show(view: ChartView): Promise<void> {
    const isShownAlready =
      this.view?.instrument.id === view.instrument.id &&
      this.view.timeframe === view.timeframe &&
      this.place.leftEdgeTime === view.leftEdgeTime &&
      !view.canLeaveSpace &&
      !view.hasNormalZoom;
    if (!isShownAlready) {
      await this.start(view);
    }
  }

  /** Also if it is on screen already, but not where it belongs. */
  async goToNewest(): Promise<void> {
    if (this.place.leftEdgeTime === null && this.snapshot.status === "ready") {
      this.place.putBack();
    } else if (this.view) {
      await this.show({ ...this.view, leftEdgeTime: null });
    }
  }

  /** A share of the screen: negative moves to older candles. Stops at the oldest loaded candle, and where the newest belongs. */
  move(screenShare: number): void {
    const visibleRange = this.rangeToMoveByKey;
    if (!visibleRange) {
      return;
    }

    const candleCount = screenShare * this.candlesOnScreen;
    if (screenShare < 0) {
      // A turn of the wheel that moves nothing would still count as a move by hand, and change the remembered place.
      const isAtOldestLoaded = visibleRange.from <= 0;
      if (!isAtOldestLoaded) {
        this.canvas.scrollBy(candleCount);
      }
      return;
    }

    const candlesToNewest = this.place.candlesToNewestPlace(visibleRange);
    if (candlesToNewest > 0) {
      this.canvas.scrollBy(Math.min(candleCount, candlesToNewest));
    }
  }

  zoom(direction: "in" | "out"): void {
    const visibleRange = this.rangeToMoveByKey;
    if (!visibleRange) {
      return;
    }

    const hasExtraSpaceOnRight =
      this.place.candlesToNewestPlace(visibleRange) < -ROUNDING_CANDLES;
    const mustKeepLeftEdge = direction === "in" && hasExtraSpaceOnRight;
    if (!mustKeepLeftEdge) {
      this.canvas.zoomOneStep(direction, "right");
      return;
    }

    // From the right, this would push the candles off a screen that is partly empty.
    this.canvas.zoomOneStep(direction, "left");
    const zoomedRange = this.canvas.visibleRange ?? visibleRange;
    const candlesToNewest = this.place.candlesToNewestPlace(zoomedRange);
    if (candlesToNewest > 0) {
      this.canvas.scrollBy(candlesToNewest);
    }
  }

  /**
   * What our server knows about the coin by now. If a newer minute was saved, this loads what the chart doesn't have
   * yet, if it is near the newest candles.
   */
  async refresh(instrument: Instrument): Promise<void> {
    const { view } = this;
    const { history } = instrument;
    if (view?.instrument.id !== instrument.id || !history) {
      return;
    }

    this.loaded.view = { ...view, instrument, history };
    this.livePrices.openOrTurnOff();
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
      // What our server says about the coin can have changed since.
      const instrument = this.view?.instrument ?? this.failedView.instrument;
      await this.start({ ...this.failedView, instrument });
      return;
    }

    this.loaded.forgetFailures();
    this.publishView();
    this.loadAhead();
  }

  private async start(chartView: ChartView): Promise<void> {
    const { instrument, timeframe } = chartView;
    const { history } = instrument;
    const isOtherInstrument = this.view?.instrument.id !== instrument.id;
    const isOtherChart =
      isOtherInstrument || this.view?.timeframe !== timeframe;

    this.latestShowNumber += 1;
    const showNumber = this.latestShowNumber;
    const earlierCandleWidth = this.place.candleWidth;
    this.loaded.startOver(history && { instrument, timeframe, history });
    this.failedView = null;
    this.pointedTime = null;
    this.stopRestTimer();
    if (isOtherChart || !history) {
      this.livePrices.startOver();
    }
    // Also a date this coin has no candles for: the next coin can have them.
    this.place.startOver(chartView.leftEdgeTime);
    if (!history) {
      this.publish(EMPTY_SNAPSHOT);
      return;
    }

    const view = { instrument, timeframe, history };
    if (isOtherInstrument) {
      this.livePrices.forgetInstrument();
      // The old picture stays until the new one is there, but its values aren't this coin's.
      this.publish({
        livePrice: null,
        candleToRead: null,
        priceDecimals: decimalsIn(instrument.lastPrice ?? ""),
      });
    }
    this.publish({
      status: "loading",
      isLoadingMoreFailed: false,
      isUpdatingFailed: false,
    });
    this.livePrices.openOrTurnOff();

    const isFirstView = this.candles.length === 0;
    const candleWidth =
      isFirstView || chartView.hasNormalZoom
        ? NORMAL_CANDLE_WIDTH
        : earlierCandleWidth;
    let picture: { run: CandleRun; isFilledWithOlder: boolean };
    try {
      picture = await this.loadPicture(
        view,
        candleWidth,
        chartView.canLeaveSpace,
      );
    } catch (error) {
      if (showNumber === this.latestShowNumber) {
        this.failedView = chartView;
        this.publish({ status: "failed", chartError: error });
      }
      return;
    }
    if (showNumber !== this.latestShowNumber) {
      return;
    }

    this.place.isFilledWithOlder = picture.isFilledWithOlder;
    this.drawPicture(picture.run, candleWidth);
    this.livePrices.connect();
    // Not before the new candles are on screen, or the old values would show as the new chart's.
    await this.place.settled();
    if (showNumber === this.latestShowNumber) {
      this.publish({ status: "ready", chartError: null });
      this.updateIfBehind();
    }
  }

  private async loadPicture(
    view: LoadedView,
    candleWidth: number,
    canLeaveSpace = false,
  ): Promise<{ run: CandleRun; isFilledWithOlder: boolean }> {
    const { latestShowNumber } = this;
    const { leftEdgeTime } = this.place;
    const candleCount = this.place.candleCountFor(candleWidth);
    const run = await this.loaded.loadPicture(view, leftEdgeTime, candleCount);
    const isMostlyEmpty =
      leftEdgeTime !== null &&
      candlesFrom(run, leftEdgeTime, view.timeframe) < candleCount / 2;
    const isFilledWithOlder = isMostlyEmpty && !canLeaveSpace;
    if (latestShowNumber !== this.latestShowNumber) {
      return { run, isFilledWithOlder };
    }

    const filledRun = isFilledWithOlder
      ? await this.loaded.loadPicture(view, null, candleCount)
      : run;
    const isResized =
      latestShowNumber === this.latestShowNumber &&
      this.place.candleCountFor(candleWidth) !== candleCount;
    return isResized
      ? this.loadPicture(view, candleWidth, canLeaveSpace)
      : { run: filledRun, isFilledWithOlder };
  }

  private drawPicture(run: CandleRun, candleWidth: number): void {
    this.loaded.replace(run);
    this.prepareCanvas(this.candles);
    this.canvas.replaceCandles(
      this.candles,
      this.place.startPlacing(candleWidth),
    );
  }

  /** For what was saved while other candles were loading. */
  private updateIfBehind(): void {
    if (this.loaded.isBehind && !this.snapshot.isUpdatingFailed) {
      void this.update();
    }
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
      this.updateIfBehind();
    }
  }

  /** Draws the newest part again. Until it is there, the old picture stays. */
  private async replaceWithNewest(): Promise<"done" | "failed"> {
    const { leftEdgeTime } = this.place;
    const run = await this.loaded.loadReplacement(
      this.place.isFollowingNewest ? null : leftEdgeTime,
      this.candlesOnScreen,
    );
    if (run === "failed") {
      return "failed";
    }
    // If the chart was moved in the meantime, the next update looks again at what is on screen.
    if (run !== "too late" && this.place.leftEdgeTime === leftEdgeTime) {
      // Older blocks still on their way belong to the run this one replaces.
      this.loaded.startOver(this.view);
      this.drawPicture(run, this.place.candleWidth);
    }
    return "done";
  }

  /**
   * Null while a key may not move the chart. During a drag, the library would count the step from where the drag began.
   * On its way to where it belongs, the chart would remember the place it is about to leave.
   */
  private get rangeToMoveByKey(): VisibleRange | null {
    const isReady = this.snapshot.status === "ready";
    const isMoving = this.canvas.isPointerDown || this.place.isOnItsWay;
    return isReady && !isMoving ? this.canvas.visibleRange : null;
  }

  private get candlesOnScreen(): number {
    return this.canvas.width / this.canvas.candleWidth;
  }

  /** The library keeps the right edge where it was, but the place to keep is the left one. */
  private onResize(): void {
    if (this.loaded.isDrawn && this.place.leftEdgeTime !== null) {
      this.place.putBack();
    } else {
      this.onView();
    }
  }

  private onView(): void {
    const isPlaceNew = this.place.onView();
    if (isPlaceNew) {
      this.applyCanvasRules();
    }
    this.publishView();
    this.loadAhead();
    this.startRestTimer();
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
        this.place.allowNewFits();
        this.prepareCanvas(change.newCandles);
        this.canvas.addCandles(this.candles);
        this.updateIfBehind();
        break;
      case "updated":
        this.drawNewest(change);
        break;
      case "dropped":
        this.place.allowNewFits();
        this.applyCanvasRules();
        this.canvas.dropCandles(this.candles, change.droppedAtStartCount);
        break;
    }
  }

  private drawNewest({ newCandles, isSameCount }: NewestChange): void {
    if (isSameCount) {
      // The price moved and the chart didn't: with a few a second, a slow phone would never see it stand still.
      this.prepareCanvas(newCandles);
      this.canvas.updateNewest(this.candles, newCandles.length);
      this.publishView();
      return;
    }

    const wasShowingWholeHistory = this.place.isShowingWholeHistory;
    this.place.allowNewFits();
    this.prepareCanvas(newCandles);
    this.canvas.updateNewest(this.candles, newCandles.length);
    if (wasShowingWholeHistory) {
      this.place.putBack();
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
      isFollowingNewest: this.place.isFollowingNewest,
      hasNewerCandles: !this.loaded.hasNewest,
      priceDecimals: this.snapshot.priceDecimals,
    });
  }

  private startRestTimer(): void {
    this.stopRestTimer();
    const restTimer = setTimeout(async () => {
      // On a slow phone, a move can still be waiting to be drawn.
      await this.canvas.nextFrame();
      if (this.restTimer === restTimer) {
        this.onRest();
      }
    }, REST_MS);
    this.restTimer = restTimer;
  }

  private stopRestTimer(): void {
    clearTimeout(this.restTimer);
    this.restTimer = undefined;
  }

  private onRest(): void {
    const { isPointerDown, visibleRange } = this.canvas;
    if (isPointerDown || !visibleRange || !this.loaded.isDrawn) {
      return;
    }

    this.place.onRest(visibleRange);
    this.loaded.dropFarBlocks(visibleRange);
  }

  private onPoint(openTime: number | null): void {
    this.pointedTime = openTime;
    this.publishView();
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
    const chosenIndex =
      this.pointedTime === null
        ? lastVisibleIndex
        : this.loaded.indexHolding(this.pointedTime);
    const isChosenVisible =
      chosenIndex > visibleRange.from - 0.5 && chosenIndex <= lastVisibleIndex;
    this.publish({
      candleToRead:
        this.candles[isChosenVisible ? chosenIndex : lastVisibleIndex] ?? null,
      drawnTimeframe: this.view?.timeframe ?? null,
      isLoadingMoreFailed: isAnySideFailed,
      isNewestVisible: this.place.isNewestVisible(visibleRange),
      isOldestVisible: this.loaded.hasOldest && visibleRange.from <= 0.5,
    });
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
