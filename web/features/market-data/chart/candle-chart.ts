import type { QueryClient } from "@tanstack/react-query";

import { type CandlesRequest, listCandles } from "@/features/market-data/api";
import {
  type BlockRange,
  blockEnd,
  blockHolding,
  blockNumbers,
  blocksBetween,
  type CandleRun,
  isBlockFinished,
  keepBlocks,
  lastBlockOf,
  reachesNewest,
  withNewestCandles,
} from "@/features/market-data/chart/candle-blocks";
import {
  type CanvasEvents,
  type ChartCanvas,
  MAX_CANDLE_WIDTH,
  type VisibleRange,
} from "@/features/market-data/chart/chart-canvas";
import {
  decimalsIn,
  mostDecimalsIn,
} from "@/features/market-data/chart/price-format";
import { marketDataKeys } from "@/features/market-data/query-keys";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/market-data/timeframes";
import type { Candle, History, Instrument } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

export type ChartView = {
  instrument: Instrument;
  timeframe: Timeframe;
  /** Null follows the newest candles. */
  leftEdgeTime: number | null;
  /** Only decides how much is shown at first. */
  rightEdgeTime?: number | null;
};

export type ChartSnapshot = {
  status: "loading" | "ready" | "failed";
  error: unknown;
  /** The one pointed at or chosen with the arrow keys, or else the last one on screen. */
  candleToRead: Candle | null;
  isLoadingMoreFailed: boolean;
  isUpdatingFailed: boolean;
  isNewestVisible: boolean;
  isOldestVisible: boolean;
  /** Only changes once the chart stands still. */
  restingLeftEdgeTime: number | null;
  priceDecimals: number;
};

type LoadedView = {
  instrument: Instrument;
  history: History;
  timeframe: Timeframe;
};
type Side = "older" | "newer";
type SideState = "idle" | "loading" | "failed";

/** Everything `CandleChart` uses of the canvas, so tests can give it another one. */
export type CandleCanvas = Pick<ChartCanvas, keyof ChartCanvas>;

const NORMAL_CANDLE_WIDTH = 8;
const SPACE_AFTER_NEWEST = 5;
const SCREENS_AHEAD = 3;
const MIN_CANDLES_AHEAD = 1000;
const MAX_CANDLES_PER_REQUEST = 1000;
/** Drawing gets slower with every block, enough for a slow phone to skip frames past about 20. */
const MAX_BLOCKS = 12;
const SPARE_BLOCKS = 2;
const REST_MS = 150;
const ZOOM_STEP = 1.25;

export const EMPTY_SNAPSHOT: ChartSnapshot = {
  status: "loading",
  error: null,
  candleToRead: null,
  isLoadingMoreFailed: false,
  isUpdatingFailed: false,
  isNewestVisible: true,
  isOldestVisible: false,
  restingLeftEdgeTime: null,
  priceDecimals: 0,
};

/** What is loaded and shown on the chart: which blocks to get, when, and what stays on screen. */
export class CandleChart {
  private readonly canvas: CandleCanvas;
  private readonly listeners = new Set<() => void>();
  private snapshot = EMPTY_SNAPSHOT;

  private view: LoadedView | null = null;
  private run: CandleRun | null = null;
  private candles: readonly Candle[] = [];
  private leftEdgeTime: number | null = null;
  private drawnInstrumentId: number | null = null;
  private pointedTime: number | null = null;
  private keyboardTime: number | null = null;

  /** Only the latest `show` may still change anything once its answer arrives. */
  private latestShowNumber = 0;
  private failedView: ChartView | null = null;
  private sides: Record<Side, SideState> = { older: "idle", newer: "idle" };
  private restTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    openCanvas: (events: CanvasEvents) => CandleCanvas,
    private readonly queryClient: QueryClient,
  ) {
    this.canvas = openCanvas({
      onView: () => this.onView(),
      onPoint: (openTime) => this.onPoint(openTime),
      onRelease: () => this.startRestTimer(),
    });
  }

  destroy(): void {
    this.latestShowNumber += 1;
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
      this.failedView === null;
    if (!isShownAlready) {
      await this.start(view);
    }
  }

  /** A newer minute was saved: load what the chart doesn't have yet, if it is near the newest candles. */
  async refresh(instrument: Instrument): Promise<void> {
    const { view, run } = this;
    const { history } = instrument;
    if (view?.instrument.id !== instrument.id || !history) {
      return;
    }

    this.view = { ...view, instrument, history };
    if (!run || this.sides.newer === "loading") {
      return;
    }

    if (history.newestOpenTime <= run.loadedUntil) {
      this.publish({ isUpdatingFailed: false });
      return;
    }

    if (reachesNewest(run, view.timeframe)) {
      await this.loadNewest(run);
    } else {
      // The last loaded block was finished already, so it hasn't changed.
      this.run = { ...run, loadedUntil: history.newestOpenTime };
    }
    this.loadAhead();
  }

  async tryAgain(): Promise<void> {
    if (this.failedView) {
      await this.start(this.failedView);
      return;
    }

    for (const side of ["older", "newer"] as const) {
      if (this.sides[side] === "failed") {
        this.sides[side] = "idle";
      }
    }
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
    if (!history) {
      return;
    }

    this.latestShowNumber += 1;
    const showNumber = this.latestShowNumber;
    const view = { instrument, timeframe, history };
    const leftEdgeTime = insideHistory(chartView.leftEdgeTime, history);
    this.view = view;
    this.run = null;
    this.leftEdgeTime = leftEdgeTime;
    this.failedView = null;
    this.pointedTime = null;
    if (this.keyboardTime !== null) {
      this.keyboardTime = null;
      this.canvas.pointAt(null);
    }
    this.sides = { older: "idle", newer: "idle" };
    clearTimeout(this.restTimer);
    this.publish({
      status: "loading",
      isLoadingMoreFailed: false,
      isUpdatingFailed: false,
    });

    const candleCount = this.candleCountFor(
      timeframe,
      leftEdgeTime,
      chartView.rightEdgeTime ?? null,
    );
    const range = this.firstBlocks(view, leftEdgeTime, candleCount);
    let blocks: Candle[][];
    try {
      blocks = await this.loadBlocks(view, range);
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

    if (this.drawnInstrumentId !== instrument.id) {
      this.drawnInstrumentId = instrument.id;
      this.publish({ priceDecimals: decimalsIn(instrument.lastPrice ?? "") });
    }
    this.setRun(
      {
        firstBlock: range.first,
        blocks,
        loadedUntil: history.newestOpenTime,
      },
      blocks.flat(),
    );
    this.canvas.replaceCandles(
      this.candles,
      this.rangeFor(leftEdgeTime, candleCount),
    );
    // Not before the new candles are on screen, or the old values would show as the new chart's.
    await this.canvas.settled();
    if (showNumber === this.latestShowNumber) {
      this.publish({ status: "ready", error: null });
    }
  }

  /** How many candles fit on screen: as wide as they are now, or so that the chosen period just fits. */
  private candleCountFor(
    timeframe: Timeframe,
    leftEdgeTime: number | null,
    rightEdgeTime: number | null,
  ): number {
    const { lengthMs, minCandleWidth } = TIMEFRAME_RULES[timeframe];
    const isFirstView = this.candles.length === 0;
    const candleWidth = isFirstView
      ? NORMAL_CANDLE_WIDTH
      : this.canvas.candleWidth;
    const mostCandles = this.canvas.width / minCandleWidth;
    const fewestCandles = this.canvas.width / MAX_CANDLE_WIDTH;

    const wantedCandles =
      leftEdgeTime !== null && rightEdgeTime !== null
        ? (rightEdgeTime - leftEdgeTime) / lengthMs
        : this.canvas.width / candleWidth;
    return Math.max(fewestCandles, Math.min(wantedCandles, mostCandles));
  }

  /** Only what the first picture needs. `loadAhead` gets the rest. */
  private firstBlocks(
    { timeframe, history }: LoadedView,
    leftEdgeTime: number | null,
    candleCount: number,
  ): BlockRange {
    const screenMs = candleCount * TIMEFRAME_RULES[timeframe].lengthMs;
    const start = leftEdgeTime ?? history.newestOpenTime - screenMs;
    return blocksBetween(start, start + screenMs, timeframe, history);
  }

  private rangeFor(
    leftEdgeTime: number | null,
    candleCount: number,
  ): VisibleRange {
    if (leftEdgeTime === null) {
      const to = this.candles.length - 1 + SPACE_AFTER_NEWEST;
      return { from: to - candleCount, to };
    }
    const from = this.indexHolding(leftEdgeTime) - 0.5;
    return { from, to: from + candleCount };
  }

  private onView(): void {
    this.rememberLeftEdge();
    this.publishView();
    this.loadAhead();
    this.startRestTimer();
  }

  /** Keeps the remembered time while its candle is still at the left edge, so switching there and back is exact. */
  private rememberLeftEdge(): void {
    const { visibleRange } = this.canvas;
    if (!this.run || !visibleRange) {
      return;
    }

    const leftIndex = Math.max(0, Math.round(visibleRange.from + 0.5));
    if (this.leftEdgeTime !== null) {
      // The library rounds to whole pixels, which can hold two of the thinnest daily candles.
      const movedCandles = leftIndex - this.indexHolding(this.leftEdgeTime);
      const isUnmoved = Math.abs(movedCandles) * this.canvas.candleWidth <= 1;
      if (isUnmoved) {
        return;
      }
    }

    this.leftEdgeTime = this.isNewestVisible(visibleRange)
      ? null
      : (this.candles[leftIndex]?.openTime ?? this.leftEdgeTime);
    this.applyCanvasRules();
  }

  private loadAhead(): void {
    const { run } = this;
    const wanted = this.blocksWanted();
    if (!run || !wanted) {
      return;
    }

    const older = { first: wanted.first, last: run.firstBlock - 1 };
    const newer = { first: lastBlockOf(run) + 1, last: wanted.last };
    void this.loadSide("older", older);
    void this.loadSide("newer", newer);
  }

  /** Everything within a few screens of what is visible. */
  private blocksWanted(): BlockRange | null {
    const { view, run } = this;
    const { visibleRange } = this.canvas;
    if (!view || !run || !visibleRange) {
      return null;
    }

    const { lengthMs } = TIMEFRAME_RULES[view.timeframe];
    const screen = visibleRange.to - visibleRange.from;
    const candlesAhead = Math.max(screen * SCREENS_AHEAD, MIN_CANDLES_AHEAD);
    const start = this.timeAt(visibleRange.from, view.timeframe);
    const end = this.timeAt(visibleRange.to, view.timeframe);
    return blocksBetween(
      start - candlesAhead * lengthMs,
      end + candlesAhead * lengthMs,
      view.timeframe,
      view.history,
    );
  }

  /** One load per side at a time, and none after a failure until `tryAgain`. */
  private async loadSide(side: Side, missing: BlockRange): Promise<void> {
    const { view } = this;
    if (!view || missing.first > missing.last || this.sides[side] !== "idle") {
      return;
    }

    const showNumber = this.latestShowNumber;
    this.sides[side] = "loading";
    try {
      const blocks = await this.loadBlocks(view, missing);
      if (showNumber !== this.latestShowNumber || !this.run) {
        return;
      }
      this.sides[side] = "idle";
      this.addBlocks(side, blocks, view.history.newestOpenTime);
    } catch {
      if (showNumber === this.latestShowNumber) {
        this.sides[side] = "failed";
        this.publishView();
      }
    }
  }

  private addBlocks(side: Side, blocks: Candle[][], loadedUntil: number): void {
    const { run } = this;
    if (!run) {
      return;
    }

    if (side === "older") {
      const firstBlock = run.firstBlock - blocks.length;
      this.setRun(
        { ...run, firstBlock, blocks: [...blocks, ...run.blocks] },
        blocks.flat(),
      );
    } else {
      this.setRun(
        { ...run, blocks: [...run.blocks, ...blocks], loadedUntil },
        blocks.flat(),
      );
    }
    this.canvas.addCandles(this.candles);
  }

  /** From the chart's newest candle on, since that one may have grown. */
  private async loadNewest(run: CandleRun): Promise<void> {
    const { view } = this;
    if (!view) {
      return;
    }

    const { timeframe, history } = view;
    const { lengthMs } = TIMEFRAME_RULES[timeframe];
    const mustReachNewest = this.snapshot.isNewestVisible;
    const lastBlockMinute = blockEnd(lastBlockOf(run), timeframe) - MINUTE_MS;
    const newestToLoad = mustReachNewest
      ? history.newestOpenTime
      : Math.min(history.newestOpenTime, lastBlockMinute);
    const count =
      Math.floor(newestToLoad / lengthMs) -
      Math.floor(run.loadedUntil / lengthMs) +
      1;
    if (count > MAX_CANDLES_PER_REQUEST) {
      await this.start({ ...view, leftEdgeTime: this.leftEdgeTime });
      return;
    }

    const showNumber = this.latestShowNumber;
    this.sides.newer = "loading";
    const request = {
      instrumentId: view.instrument.id,
      timeframe,
      until: newestToLoad + MINUTE_MS,
      count,
    };
    try {
      const newestCandles = await this.load(request, newestToLoad);
      if (showNumber !== this.latestShowNumber || !this.run) {
        return;
      }
      this.sides.newer = "idle";
      this.setRun(
        withNewestCandles(
          this.run,
          newestCandles,
          timeframe,
          history.newestOpenTime,
        ),
        newestCandles,
      );
      this.canvas.updateNewest(this.candles, newestCandles.length);
      this.publish({ isUpdatingFailed: false });
    } catch {
      if (showNumber === this.latestShowNumber) {
        this.sides.newer = "idle";
        this.publish({ isUpdatingFailed: true });
      }
    }
  }

  private loadBlocks(view: LoadedView, range: BlockRange): Promise<Candle[][]> {
    const { instrument, timeframe, history } = view;
    const requests = blockNumbers(range).map((block) => {
      const isFinished = isBlockFinished(
        block,
        timeframe,
        history.newestOpenTime,
      );
      const request = {
        instrumentId: instrument.id,
        timeframe,
        until: blockEnd(block, timeframe),
        count: TIMEFRAME_RULES[timeframe].candlesPerBlock,
      };
      return this.load(
        request,
        isFinished ? "finished" : history.newestOpenTime,
      );
    });
    return Promise.all(requests);
  }

  /**
   * Views share requests, so one is never cancelled here: that would also fail the view that needs it next.
   *
   * Waits for the canvas too, which would forget where it was moving to if its candles changed.
   */
  private async load(
    request: CandlesRequest,
    version: "finished" | number,
  ): Promise<Candle[]> {
    const candles = await this.queryClient.fetchQuery({
      queryKey: marketDataKeys.candles(request, version),
      queryFn: ({ signal }) => listCandles(request, signal),
      staleTime: Number.POSITIVE_INFINITY,
      // Fail when offline, instead of waiting without a word.
      networkMode: "always",
    });
    await this.canvas.settled();
    return candles;
  }

  private setRun(run: CandleRun, newCandles: readonly Candle[] = []): void {
    this.run = run;
    this.candles = run.blocks.flat();
    this.publish({
      priceDecimals: Math.max(
        this.snapshot.priceDecimals,
        mostDecimalsIn(newCandles),
      ),
    });
    this.applyCanvasRules();
  }

  private applyCanvasRules(): void {
    const { view, run } = this;
    if (!view || !run) {
      return;
    }

    this.canvas.applyRules({
      timeframe: view.timeframe,
      isFollowingNewest: this.leftEdgeTime === null,
      hasNewerCandles: !reachesNewest(run, view.timeframe),
      priceDecimals: this.snapshot.priceDecimals,
    });
  }

  private startRestTimer(): void {
    clearTimeout(this.restTimer);
    this.restTimer = setTimeout(() => this.onRest(), REST_MS);
  }

  private onRest(): void {
    if (this.canvas.isPointerDown || !this.run) {
      return;
    }

    this.dropFarBlocks();
    this.publish({ restingLeftEdgeTime: this.leftEdgeTime });
  }

  /** Only while nothing moves: doing it under a finger skips frames and makes the chart jump. */
  private dropFarBlocks(): void {
    const { run } = this;
    const wanted = this.blocksWanted();
    if (!run || !wanted || run.blocks.length <= MAX_BLOCKS) {
      return;
    }

    const keptRun = keepBlocks(run, {
      first: wanted.first - SPARE_BLOCKS,
      last: wanted.last + SPARE_BLOCKS,
    });
    const droppedBlocks = run.blocks.slice(
      0,
      keptRun.firstBlock - run.firstBlock,
    );
    this.setRun(keptRun);
    this.canvas.dropCandles(this.candles, droppedBlocks.flat().length);
  }

  private onPoint(openTime: number | null): void {
    this.pointedTime = openTime;
    this.keyboardTime = null;
    this.publishView();
  }

  private pointAtNeighbour(step: -1 | 1): void {
    const { visibleRange } = this.canvas;
    const startCandle = this.snapshot.candleToRead;
    if (!visibleRange || !startCandle) {
      return;
    }

    const index = clamp(
      this.indexHolding(startCandle.openTime) + step,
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
      this.canvas.moveTo(shifted(visibleRange, stepsOffScreen));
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
    if (!visibleRange) {
      return;
    }

    const screen = visibleRange.to - visibleRange.from;
    const step = clamp(
      screens * screen,
      -0.5 - visibleRange.from,
      Math.max(0, this.candles.length - 0.5 - visibleRange.to),
    );
    this.canvas.moveTo(shifted(visibleRange, step));
  }

  private zoom(factor: number): void {
    const { view } = this;
    const { visibleRange, width } = this.canvas;
    if (!view || !visibleRange) {
      return;
    }

    const { minCandleWidth } = TIMEFRAME_RULES[view.timeframe];
    const screen = visibleRange.to - visibleRange.from;
    const newScreen = clamp(
      screen * factor,
      width / MAX_CANDLE_WIDTH,
      width / minCandleWidth,
    );
    // Following the newest, that end stays. Otherwise the middle does.
    const share = this.leftEdgeTime === null ? 1 : 0.5;
    const from = visibleRange.from + (screen - newScreen) * share;
    this.canvas.moveTo({ from, to: from + newScreen });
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
    const { run, view } = this;
    const { visibleRange } = this.canvas;
    const isAnySideFailed = Object.values(this.sides).includes("failed");
    if (!run || !view || !visibleRange) {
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
      chosenTime === null ? lastVisibleIndex : this.indexHolding(chosenTime);
    const isChosenVisible =
      chosenIndex > visibleRange.from - 0.5 && chosenIndex <= lastVisibleIndex;
    const oldestBlock = blockHolding(
      view.history.oldestOpenTime,
      view.timeframe,
    );
    this.publish({
      candleToRead:
        this.candles[isChosenVisible ? chosenIndex : lastVisibleIndex] ?? null,
      isLoadingMoreFailed: isAnySideFailed,
      isNewestVisible: this.isNewestVisible(visibleRange),
      isOldestVisible:
        run.firstBlock === oldestBlock && visibleRange.from <= 0.5,
    });
  }

  private isNewestVisible({ to }: VisibleRange): boolean {
    const { run, view } = this;
    const newestIndex = this.candles.length - 1;
    return (
      run !== null &&
      view !== null &&
      reachesNewest(run, view.timeframe) &&
      to >= newestIndex
    );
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

  /** The candle holding this time, or the first one after it if Binance has none there. */
  private indexHolding(time: number): number {
    const { lengthMs } = TIMEFRAME_RULES[this.view?.timeframe ?? "1m"];
    let low = 0;
    let high = this.candles.length - 1;
    while (low < high) {
      const middle = Math.floor((low + high) / 2);
      const isBefore = (this.candles[middle]?.openTime ?? 0) + lengthMs <= time;
      if (isBefore) {
        low = middle + 1;
      } else {
        high = middle;
      }
    }
    return low;
  }

  /** Past either end, it counts on as if the candles did. */
  private timeAt(index: number, timeframe: Timeframe): number {
    const { lengthMs } = TIMEFRAME_RULES[timeframe];
    const nearestIndex = clamp(Math.round(index), 0, this.candles.length - 1);
    const nearestTime =
      this.candles[nearestIndex]?.openTime ?? this.leftEdgeTime ?? 0;
    return nearestTime + (index - nearestIndex) * lengthMs;
  }
}

/** Null, for the newest candles, if the time is past them. */
function insideHistory(time: number | null, history: History): number | null {
  if (time === null || time > history.newestOpenTime) {
    return null;
  }
  return Math.max(time, history.oldestOpenTime);
}

function shifted({ from, to }: VisibleRange, step: number): VisibleRange {
  return { from: from + step, to: to + step };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
