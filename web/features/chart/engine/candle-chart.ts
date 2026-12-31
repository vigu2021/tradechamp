import type { QueryClient } from "@tanstack/react-query";

import {
  type CandleRun,
  candlesFrom,
} from "@/features/chart/engine/candle-blocks";
import type {
  CanvasEvents,
  ChartCanvas,
} from "@/features/chart/engine/chart-canvas";
import { ChartPlace, type Zoom } from "@/features/chart/engine/chart-place";
import type {
  LiveCandles,
  LiveStatus,
} from "@/features/chart/engine/live-candles";
import { type FeedMemory, LiveFeed } from "@/features/chart/engine/live-feed";
import {
  type CandlesChange,
  LoadedCandles,
  type LoadedView,
  type NewestChange,
} from "@/features/chart/engine/loaded-candles";
import { decimalsIn, mostDecimalsIn } from "@/features/chart/price-format";
import { candleCountIn } from "@/features/chart/timeframes";
import type { Candle, Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";
import { clamp } from "@/lib/clamp";
import type { History } from "@/lib/coins";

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

/** From Binance, however old the candles on screen are. */
export type LivePrice = {
  instrumentId: number;
  /** Binance's exact text. */
  price: string;
  /** Every trade up to this moment is in it. */
  knownUntil: number;
  /** False once it can be an old one. A switch of timeframe has 3 seconds to connect again: the price is the same. */
  isLive: boolean;
};

export type ChartSnapshot = {
  status: "loading" | "ready" | "failed";
  chartError: unknown;
  /** The one pointed at or chosen with the arrow keys, or else the last one on screen. */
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
  /** Only changes once the chart stands still. */
  restingLeftEdgeTime: number | null;
  priceDecimals: number;
  /** The open time of the last candle there is on the chart, on screen or not. */
  newestCandleTime: number | null;
};

/** Everything `CandleChart` uses of the canvas, so tests can give it another one. */
export type CandleCanvas = Pick<ChartCanvas, keyof ChartCanvas>;

const NORMAL_CANDLE_WIDTH = 8;
const REST_MS = 150;
const ZOOM_STEP = 1.25;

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
  restingLeftEdgeTime: null,
  priceDecimals: 0,
  newestCandleTime: null,
};

/**
 * What the chart shows: which coin and timeframe, and the candle to read. `LoadedCandles` gets the candles, `LiveFeed`
 * the live ones, and `ChartPlace` knows which part of them to show.
 */
export class CandleChart {
  private readonly canvas: CandleCanvas;
  private readonly loaded: LoadedCandles;
  private readonly place: ChartPlace;
  private readonly listeners = new Set<() => void>();
  private snapshot = EMPTY_SNAPSHOT;

  private feed: LiveFeed | null = null;
  private readonly feedMemory: FeedMemory = {
    patienceUntil: null,
    slowDownUntil: 0,
  };
  private isRemoved = false;
  /** The newest live candles, while the canvas isn't ready for them. */
  private waitingLive: LiveCandles | null = null;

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
  }

  destroy(): void {
    this.latestShowNumber += 1;
    this.closeFeed();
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

  /** What the chart is on, or null for a coin without candles. */
  get shownView(): ChartView | null {
    return (
      this.view && { ...this.view, leftEdgeTime: this.currentLeftEdgeTime }
    );
  }

  /** The first candle on screen, also while following the newest. */
  get firstVisibleTime(): number | null {
    return this.place.firstVisibleTime;
  }

  get width(): number {
    return this.canvas.width;
  }

  /** Does nothing if the chart already shows it. The latest call wins. */
  async show(view: ChartView): Promise<void> {
    const isShownAlready =
      this.view?.instrument.id === view.instrument.id &&
      this.view.timeframe === view.timeframe &&
      this.place.leftEdgeTime ===
        placeToRemember(view.leftEdgeTime, this.view.history) &&
      !view.rightEdgeTime &&
      !(view.canLeaveSpace && this.place.isFilledWithOlder) &&
      !view.hasNormalZoom &&
      this.failedView === null;
    if (!isShownAlready) {
      await this.start(view);
    }
  }

  /**
   * What our server knows about the coin by now. If a newer minute was saved, this loads what the chart doesn't have
   * yet, if it is near the newest candles.
   */
  async refresh(instrument: Instrument, isRemoved: boolean): Promise<void> {
    const { view } = this;
    const { history } = instrument;
    if (view?.instrument.id !== instrument.id || !history) {
      return;
    }

    this.loaded.view = { ...view, instrument, history };
    this.isRemoved = isRemoved;
    this.openOrCloseFeed();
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

  /** Returns whether the chart uses this key. */
  handleKey(key: string): boolean {
    const actions: Record<string, () => void> = {
      ArrowLeft: () => this.pointAtNeighbour(-1),
      ArrowRight: () => this.pointAtNeighbour(1),
      PageUp: () => this.moveByScreens(-1),
      PageDown: () => this.moveByScreens(1),
      Home: () => this.showEnd("oldest"),
      End: () => this.showEnd("newest"),
      "+": () => this.place.zoomBy(1 / ZOOM_STEP),
      "=": () => this.place.zoomBy(1 / ZOOM_STEP),
      "-": () => this.place.zoomBy(ZOOM_STEP),
    };
    const act = Object.hasOwn(actions, key) ? actions[key] : undefined;
    act?.();
    return act !== undefined;
  }

  private async start(chartView: ChartView): Promise<void> {
    const { instrument, timeframe } = chartView;
    const { history } = instrument;
    const isOtherInstrument = this.view?.instrument.id !== instrument.id;
    const isOtherChart =
      isOtherInstrument || this.view?.timeframe !== timeframe;

    this.latestShowNumber += 1;
    const showNumber = this.latestShowNumber;
    const earlierZoom = this.place.currentZoom;
    this.loaded.startOver(history && { instrument, timeframe, history });
    this.failedView = null;
    this.pointedTime = null;
    this.clearKeyboardPoint();
    this.stopRestTimer();
    if (isOtherChart || !history) {
      this.closeFeed();
      this.loaded.setLive(null);
    }
    if (!history) {
      this.place.startOver(null);
      this.publish(EMPTY_SNAPSHOT);
      return;
    }

    const view = { instrument, timeframe, history };
    const leftEdgeTime = placeToRemember(chartView.leftEdgeTime, history);
    this.place.startOver(leftEdgeTime);
    if (isOtherInstrument) {
      this.isRemoved = false;
      this.feedMemory.patienceUntil = null;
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
      restingLeftEdgeTime: leftEdgeTime,
    });
    this.openOrCloseFeed();

    const zoom = this.zoomFor(chartView, history, earlierZoom);
    let picture: { run: CandleRun; isFilledWithOlder: boolean };
    try {
      picture = await this.loadPicture(view, chartView, zoom);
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
    this.drawPicture(picture.run, zoom);
    this.feed?.connect();
    // Not before the new candles are on screen, or the old values would show as the new chart's.
    await this.place.settled();
    if (showNumber === this.latestShowNumber) {
      this.publish({ status: "ready", chartError: null });
      this.updateIfBehind();
    }
  }

  /** It only connects once there are saved candles to go on from. */
  private openOrCloseFeed(): void {
    const { view } = this;
    if (!view || this.isRemoved || !view.instrument.isTrading) {
      this.closeFeed();
      this.feedMemory.patienceUntil = null;
      this.loaded.endLive();
      const { livePrice } = this.snapshot;
      this.publish({
        liveStatus: "off",
        livePrice: livePrice && { ...livePrice, isLive: false },
      });
      return;
    }

    if (!this.feed) {
      const { instrument, timeframe } = view;
      this.feed = new LiveFeed(
        {
          symbol: instrument.symbol,
          timeframe,
          newestSavedMinute: () => this.loaded.newestSavedMinute,
        },
        this.feedMemory,
        (live) => this.onLive(live, instrument.id),
      );
      this.publish({ liveStatus: "connecting" });
    }
    if (this.loaded.isDrawn) {
      this.feed.connect();
    }
  }

  private closeFeed(): void {
    this.feed?.close();
    this.feed = null;
    this.waitingLive = null;
  }

  /** The price doesn't wait for the canvas: in a hidden tab that stops drawing, and the tab's title has the price. */
  private onLive(live: LiveCandles, instrumentId: number): void {
    const newestCandle = live.candles.at(-1);
    const isLive = live.status === "live";
    const { livePrice } = this.snapshot;
    this.publish({
      liveStatus: live.status,
      livePrice: newestCandle
        ? {
            instrumentId,
            price: newestCandle.exact.close,
            knownUntil: live.knownUntil,
            isLive,
          }
        : livePrice && { ...livePrice, isLive },
    });

    const isWaitingAlready = this.waitingLive !== null;
    this.waitingLive = live;
    if (!isWaitingAlready) {
      void this.drawLiveOnceSettled();
    }
  }

  /** The library forgets where it was going if its candles change on the way. Only the newest version is drawn. */
  private async drawLiveOnceSettled(): Promise<void> {
    await this.place.settled();
    const live = this.waitingLive;
    this.waitingLive = null;
    if (live) {
      this.loaded.setLive(live);
    }
  }

  private async loadPicture(
    view: LoadedView,
    { canLeaveSpace = false }: ChartView,
    zoom: Zoom,
  ): Promise<{ run: CandleRun; isFilledWithOlder: boolean }> {
    const { latestShowNumber } = this;
    const { leftEdgeTime } = this.place;
    const candleCount = this.place.candleCountFor(zoom);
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
      this.place.candleCountFor(zoom) !== candleCount;
    return isResized
      ? this.loadPicture(view, { ...view, leftEdgeTime, canLeaveSpace }, zoom)
      : { run: filledRun, isFilledWithOlder };
  }

  private drawPicture(run: CandleRun, zoom: Zoom): void {
    this.loaded.replace(run);
    this.prepareCanvas(this.candles);
    this.canvas.replaceCandles(this.candles, this.place.startPlacing(zoom));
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
      this.drawPicture(run, this.place.currentZoom);
    }
    return "done";
  }

  /** Candles as wide as they are now, or the chosen period. */
  private zoomFor(
    { rightEdgeTime, timeframe, hasNormalZoom }: ChartView,
    { oldestOpenTime }: History,
    earlierZoom: Zoom,
  ): Zoom {
    const { leftEdgeTime } = this.place;
    if (leftEdgeTime !== null && rightEdgeTime) {
      const start = Math.max(leftEdgeTime, oldestOpenTime);
      return { candleCount: candleCountIn(start, rightEdgeTime, timeframe) };
    }
    const isFirstView = this.candles.length === 0;
    return isFirstView || hasNormalZoom
      ? { candleWidth: NORMAL_CANDLE_WIDTH }
      : earlierZoom;
  }

  private get candlesOnScreen(): number {
    return this.canvas.width / this.canvas.candleWidth;
  }

  /** The library keeps the right edge where it was, but the place to keep is the left one. */
  private onResize(): void {
    if (this.loaded.isDrawn && this.place.leftEdgeTime !== null) {
      this.place.putBack(this.place.currentZoom);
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
    this.keepCrosshairOnCandle();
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
      this.keepCrosshairOnCandle();
      return;
    }

    const wasShowingWholeHistory = this.place.isShowingWholeHistory;
    this.place.allowNewFits();
    this.prepareCanvas(newCandles);
    this.canvas.updateNewest(this.candles, newCandles.length);
    if (wasShowingWholeHistory) {
      this.place.putBack(this.place.currentZoom);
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
    this.publish({ restingLeftEdgeTime: this.place.leftEdgeTime });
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

  /** The library leaves the crosshair where it is on screen when the candles move under it. */
  private keepCrosshairOnCandle(): void {
    if (this.keyboardTime === null) {
      return;
    }

    const { candleToRead } = this.snapshot;
    if (candleToRead?.openTime === this.keyboardTime) {
      this.canvas.pointAt(candleToRead);
    } else {
      this.clearKeyboardPoint();
    }
  }

  private pointAtNeighbour(step: -1 | 1): void {
    const { visibleRange } = this.canvas;
    // On the way to a candle off the screen, the one to read isn't that one yet.
    const startTime =
      this.keyboardTime ?? this.snapshot.candleToRead?.openTime ?? null;
    if (!this.loaded.isDrawn || !visibleRange || startTime === null) {
      return;
    }

    const index = clamp(
      this.loaded.indexHolding(startTime) + step,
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
      // Or the library reports the candle that moves under a still mouse, as if the mouse had chosen it.
      this.canvas.pointAt(null);
      this.place.moveByCandles(stepsOffScreen);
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
    this.clearKeyboardPoint();
    this.place.moveByScreens(screens);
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
      newestCandleTime: this.candles.at(-1)?.openTime ?? null,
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

/** Null, for the newest candles, if the time is past them. One before the history stays: the next coin may be older. */
function placeToRemember(
  time: number | null,
  { newestOpenTime }: History,
): number | null {
  return time !== null && time > newestOpenTime ? null : time;
}
