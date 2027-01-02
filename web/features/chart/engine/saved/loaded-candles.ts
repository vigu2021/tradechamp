import type { QueryClient } from "@tanstack/react-query";

import { type CandlesRequest, listCandles } from "@/features/chart/api";
import type { VisibleRange } from "@/features/chart/engine/canvas/chart-canvas";
import {
  type LiveCandles,
  withLiveCandles,
} from "@/features/chart/engine/live/live-candles";
import {
  type BlockRange,
  blockEnd,
  blockHolding,
  blockNumbers,
  blockRequest,
  blocksBetween,
  type CandleRun,
  candlesFrom,
  keepCandles,
  lastBlockOf,
  reachesNewest,
  withNewestCandles,
} from "@/features/chart/engine/saved/candle-blocks";
import { chartKeys } from "@/features/chart/query-keys";
import { MINUTE_MS, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Candle, Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";
import type { History } from "@/lib/coins";

const SCREENS_AHEAD = 3;
const MIN_CANDLES_AHEAD = 1000;
const MAX_CANDLES_PER_REQUEST = 1000;
/** Drawing gets slower with every block, enough for a slow phone to skip frames past about 20. */
const MAX_BLOCKS = 12;
const SPARE_BLOCKS = 2;

export type LoadedView = {
  instrument: Instrument;
  history: History;
  timeframe: Timeframe;
};

/** The newest `newCandles.length` are new, or have other values. */
export type NewestChange = {
  kind: "updated";
  newCandles: readonly Candle[];
  isSameCount: boolean;
};

export type CandlesChange =
  | { kind: "added"; newCandles: readonly Candle[] }
  | NewestChange
  | { kind: "dropped"; droppedAtStartCount: number };

type LoadedCandlesEvents = {
  /** `candles` has just changed: draw it before anything else can change it again. */
  onChange: (change: CandlesChange) => void;
  onSideFailed: () => void;
};

type Side = "older" | "newer";
type SideState = "idle" | "loading" | "failed";

/**
 * The candles on the chart: one unbroken run of saved blocks, what is being loaded next to it, and the live candles
 * after it.
 */
export class LoadedCandles {
  candles: readonly Candle[] = [];
  view: LoadedView | null = null;

  private run: CandleRun | null = null;
  private liveCandles: LiveCandles | null = null;
  private sides: Record<Side, SideState> = { older: "idle", newer: "idle" };
  /** An answer only counts if this is still the number it was asked for under. */
  private loadNumber = 0;

  constructor(
    private readonly queryClient: QueryClient,
    /** Resolves once the canvas has moved, which it would forget to do if its candles changed first. */
    private readonly canvasSettled: () => Promise<void>,
    private readonly events: LoadedCandlesEvents,
  ) {}

  /** False from `startOver` until `replace`. */
  get isDrawn(): boolean {
    return this.run !== null;
  }

  get isAnySideFailed(): boolean {
    return Object.values(this.sides).includes("failed");
  }

  /** Whether they go up to the newest candle we knew of when they were loaded. */
  get hasNewest(): boolean {
    return (
      this.run !== null &&
      this.view !== null &&
      reachesNewest(this.run, this.view.timeframe)
    );
  }

  get hasOldest(): boolean {
    return (
      this.run !== null &&
      this.view !== null &&
      this.run.firstBlock ===
        blockHolding(this.view.history.oldestOpenTime, this.view.timeframe)
    );
  }

  /** Whether minutes were saved that we don't have, or null while that part is still loading. */
  get isBehind(): boolean | null {
    if (!this.view || !this.run || this.sides.newer === "loading") {
      return null;
    }
    return this.view.history.newestOpenTime > this.run.loadedUntil;
  }

  /** The newest minute our server gave us, or can give us while the chart is at older candles. */
  get newestSavedMinute(): number {
    return this.run && this.hasNewest
      ? this.run.loadedUntil
      : (this.view?.history.newestOpenTime ?? 0);
  }

  /** Null takes them off the chart. Kept, but not drawn, while the run doesn't go up to the newest saved candle. */
  setLiveCandles(liveCandles: LiveCandles | null): void {
    this.liveCandles = liveCandles;
    if (this.run) {
      this.redraw(this.run);
    }
  }

  /** They stay on the chart until our server knows more. */
  markLiveCandlesAsLost(): void {
    if (this.liveCandles?.status === "live") {
      this.setLiveCandles({ ...this.liveCandles, status: "lost" });
    }
  }

  /** For another view. `candles` stays what is on screen until `replace`, but nothing still loading is added to it. */
  startOver(view: LoadedView | null): void {
    this.loadNumber += 1;
    this.view = view;
    this.run = null;
    this.sides = { older: "idle", newer: "idle" };
  }

  /** Only what the first picture needs. `loadAhead` gets the rest. */
  async loadPicture(
    view: LoadedView,
    leftEdgeTime: number | null,
    candleCount: number,
  ): Promise<CandleRun> {
    const { loadNumber } = this;
    const { timeframe, history } = view;
    const screenMs = candleCount * TIMEFRAME_RULES[timeframe].lengthMs;
    const start = leftEdgeTime ?? history.newestOpenTime - screenMs;
    const range = blocksBetween(start, start + screenMs, timeframe, history);
    const run: CandleRun = {
      firstBlock: range.first,
      blocks: await this.loadBlocks(view, range),
      loadedUntil: history.newestOpenTime,
    };

    // A coin can go untraded for weeks, so the blocks of one screen can hold too few candles, or none.
    const oldestBlock = blockHolding(history.oldestOpenTime, timeframe);
    const newestBlock = blockHolding(history.newestOpenTime, timeframe);
    while (
      loadNumber === this.loadNumber &&
      candlesFrom(run, leftEdgeTime ?? 0, timeframe) < candleCount
    ) {
      const nextBlock =
        leftEdgeTime === null ? run.firstBlock - 1 : lastBlockOf(run) + 1;
      if (nextBlock < oldestBlock || nextBlock > newestBlock) {
        break;
      }
      const nextRange = { first: nextBlock, last: nextBlock };
      const nextBlocks = await this.loadBlocks(view, nextRange);
      if (leftEdgeTime === null) {
        run.firstBlock = nextBlock;
        run.blocks.unshift(...nextBlocks);
      } else {
        run.blocks.push(...nextBlocks);
      }
    }
    return run;
  }

  replace(run: CandleRun): void {
    this.run = run;
    const savedCandles = run.blocks.flat();
    if (this.liveCandles && this.view && this.hasNewest) {
      this.candles = withLiveCandles(
        savedCandles,
        this.liveCandles,
        run.loadedUntil,
        this.view.timeframe,
      );
    } else {
      this.candles = savedCandles;
    }
  }

  /** Lets the sides that failed load again. */
  forgetFailures(): void {
    for (const side of ["older", "newer"] as const) {
      if (this.sides[side] === "failed") {
        this.sides[side] = "idle";
      }
    }
  }

  /** Loads everything within a few screens of what is visible. */
  loadAhead(visibleRange: VisibleRange): void {
    const { view, run } = this;
    if (!view || !run) {
      return;
    }

    const { timeframe, history } = view;
    const { candlesPerBlock } = TIMEFRAME_RULES[timeframe];
    const candlesAhead = candlesAheadOf(visibleRange);
    const blocksFor = (loadedCandles: number) =>
      Math.max(0, Math.ceil((candlesAhead - loadedCandles) / candlesPerBlock));
    const lastBlock = lastBlockOf(run);

    void this.loadSide("older", {
      first: Math.max(
        run.firstBlock - blocksFor(Math.max(0, visibleRange.from)),
        blockHolding(history.oldestOpenTime, timeframe),
      ),
      last: run.firstBlock - 1,
    });
    // Going on past a last block that has grown would leave a hole where it did: `loadNewest` gets that part first.
    const isLastBlockComplete =
      !reachesNewest(run, timeframe) ||
      run.loadedUntil >= history.newestOpenTime;
    if (isLastBlockComplete) {
      const loadedAfter = Math.max(0, this.candles.length - visibleRange.to);
      void this.loadSide("newer", {
        first: lastBlock + 1,
        last: Math.min(
          lastBlock + blocksFor(loadedAfter),
          blockHolding(history.newestOpenTime, timeframe),
        ),
      });
    }
  }

  /** Loads from our newest candle on, since that one may have grown. "too many" is more than one request can hold. */
  async loadNewest(
    mustReachNewest: boolean,
  ): Promise<"done" | "too many" | "failed"> {
    const { view, run } = this;
    if (!view || !run) {
      return "done";
    }

    const { timeframe, history } = view;
    if (!reachesNewest(run, timeframe)) {
      // The last loaded block was finished already, so it hasn't changed.
      this.run = { ...run, loadedUntil: history.newestOpenTime };
      return "done";
    }

    const { lengthMs } = TIMEFRAME_RULES[timeframe];
    const lastBlockMinute = blockEnd(lastBlockOf(run), timeframe) - MINUTE_MS;
    // Live candles go on from the newest saved one: stopping at the end of a block would take them off the chart.
    const newestToLoad =
      mustReachNewest || this.liveCandles
        ? history.newestOpenTime
        : Math.min(history.newestOpenTime, lastBlockMinute);
    const count =
      Math.floor(newestToLoad / lengthMs) -
      Math.floor(run.loadedUntil / lengthMs) +
      1;
    if (count > MAX_CANDLES_PER_REQUEST) {
      return "too many";
    }

    const request = {
      instrumentId: view.instrument.id,
      timeframe,
      until: newestToLoad + MINUTE_MS,
      count,
    };
    const newestCandles = await this.asNewerSide(this.load(request));
    if (newestCandles === "failed") {
      return "failed";
    }
    if (newestCandles !== "too late" && this.run) {
      this.redraw(
        withNewestCandles(
          this.run,
          newestCandles,
          timeframe,
          history.newestOpenTime,
        ),
      );
    }
    return "done";
  }

  /** A run to `replace` this one with. */
  async loadReplacement(
    leftEdgeTime: number | null,
    candleCount: number,
  ): Promise<CandleRun | "failed" | "too late"> {
    return this.view
      ? this.asNewerSide(this.loadPicture(this.view, leftEdgeTime, candleCount))
      : "too late";
  }

  /**
   * Only while nothing moves: doing it under a finger skips frames and makes the chart jump. And only while nothing
   * loads: an answer is added next to the block that was the last one when it was asked for.
   */
  dropFarBlocks(visibleRange: VisibleRange): void {
    const { view, run } = this;
    const isLoading = Object.values(this.sides).includes("loading");
    if (!view || !run || isLoading) {
      return;
    }

    const { candlesPerBlock } = TIMEFRAME_RULES[view.timeframe];
    const candlesToKeep =
      candlesAheadOf(visibleRange) + SPARE_BLOCKS * candlesPerBlock;
    const keptRun = keepCandles(
      run,
      visibleRange.from - candlesToKeep,
      visibleRange.to + candlesToKeep,
    );
    const isNothingFar = keptRun.blocks.length === run.blocks.length;
    if (run.blocks.length <= MAX_BLOCKS || isNothingFar) {
      return;
    }

    const droppedBlocks = run.blocks.slice(
      0,
      keptRun.firstBlock - run.firstBlock,
    );
    this.replace(keptRun);
    this.events.onChange({
      kind: "dropped",
      droppedAtStartCount: droppedBlocks.flat().length,
    });
  }

  /** The candle holding this time, or the first one after it if Binance has none there. */
  indexHolding(time: number): number {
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

  /** Says nothing if every candle still has the same values. */
  private redraw(run: CandleRun): void {
    const earlierCandles = this.candles;
    this.replace(run);
    const firstChangedIndex = findFirstChangedIndex(
      earlierCandles,
      this.candles,
    );
    if (firstChangedIndex !== null) {
      this.events.onChange({
        kind: "updated",
        newCandles: this.candles.slice(firstChangedIndex),
        isSameCount: this.candles.length === earlierCandles.length,
      });
    }
  }

  /** One load per side at a time, and none after a failure until `forgetFailures`. */
  private async loadSide(side: Side, missing: BlockRange): Promise<void> {
    const { view } = this;
    if (!view || missing.first > missing.last || this.sides[side] !== "idle") {
      return;
    }

    const loadNumber = this.loadNumber;
    this.sides[side] = "loading";
    let blocks: Candle[][];
    try {
      blocks = await this.loadBlocks(view, missing);
    } catch {
      if (loadNumber === this.loadNumber) {
        this.sides[side] = "failed";
        this.events.onSideFailed();
      }
      return;
    }
    if (loadNumber === this.loadNumber) {
      this.sides[side] = "idle";
      this.addBlocks(side, blocks, view.history.newestOpenTime);
    }
  }

  /** Keeps the newer side busy meanwhile. An answer is "too late" once another view was opened. */
  private async asNewerSide<Answer>(
    loading: Promise<Answer>,
  ): Promise<Answer | "failed" | "too late"> {
    const { loadNumber } = this;
    this.sides.newer = "loading";
    const answer = await loading.catch(() => "failed" as const);
    if (loadNumber !== this.loadNumber) {
      return "too late";
    }
    this.sides.newer = "idle";
    return answer;
  }

  private addBlocks(side: Side, blocks: Candle[][], loadedUntil: number): void {
    const { run } = this;
    if (!run) {
      return;
    }

    if (side === "older") {
      const firstBlock = run.firstBlock - blocks.length;
      this.replace({ ...run, firstBlock, blocks: [...blocks, ...run.blocks] });
    } else {
      this.replace({ ...run, blocks: [...run.blocks, ...blocks], loadedUntil });
    }
    this.events.onChange({ kind: "added", newCandles: blocks.flat() });
  }

  private loadBlocks(view: LoadedView, range: BlockRange): Promise<Candle[][]> {
    const { instrument, timeframe, history } = view;
    const { newestOpenTime } = history;
    const requests = blockNumbers(range).map((block) =>
      this.load({
        instrumentId: instrument.id,
        timeframe,
        ...blockRequest(block, timeframe, newestOpenTime),
      }),
    );
    return Promise.all(requests);
  }

  /** Views share requests, so one is never cancelled here: that would also fail the view that needs it next. */
  private async load(request: CandlesRequest): Promise<Candle[]> {
    const candles = await this.queryClient.fetchQuery({
      queryKey: chartKeys.candles(request),
      queryFn: ({ signal }) => listCandles(request, signal),
      staleTime: Number.POSITIVE_INFINITY,
    });
    await this.canvasSettled();
    return candles;
  }
}

/** Just past the last candle if the only change is that some at the end are gone. Null if nothing changed. */
function findFirstChangedIndex(
  earlierCandles: readonly Candle[],
  candles: readonly Candle[],
): number | null {
  const changedIndex = candles.findIndex((candle, index) => {
    const earlierCandle = earlierCandles[index];
    return !earlierCandle || !hasSameValues(candle, earlierCandle);
  });
  if (changedIndex !== -1) {
    return changedIndex;
  }
  return candles.length < earlierCandles.length ? candles.length : null;
}

function hasSameValues(candle: Candle, otherCandle: Candle): boolean {
  return (
    candle === otherCandle ||
    (candle.openTime === otherCandle.openTime &&
      candle.open === otherCandle.open &&
      candle.high === otherCandle.high &&
      candle.low === otherCandle.low &&
      candle.close === otherCandle.close &&
      candle.volume === otherCandle.volume)
  );
}

/** How many candles to have ready on each side of the screen. */
function candlesAheadOf({ from, to }: VisibleRange): number {
  return Math.max((to - from) * SCREENS_AHEAD, MIN_CANDLES_AHEAD);
}
