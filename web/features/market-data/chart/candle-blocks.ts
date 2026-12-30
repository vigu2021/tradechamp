/** History is asked for in fixed blocks counted from 1970, so scrolling and jumping share the same requests. */
import {
  MINUTE_MS,
  TIMEFRAME_RULES,
} from "@/features/market-data/chart/timeframes";
import type { Candle, History } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

/** Blocks `first` to `last`, both included. */
export type BlockRange = { first: number; last: number };

/** The blocks on the chart: an unbroken row of them, each with its candles, oldest first. */
export type CandleRun = {
  firstBlock: number;
  /** A block can be empty, when Binance was down for all of it. */
  blocks: Candle[][];
  /** The newest saved minute when the last block was loaded. */
  loadedUntil: number;
};

export function blockHolding(time: number, timeframe: Timeframe): number {
  return Math.floor(time / blockLength(timeframe));
}

/** Where the next block starts. */
export function blockEnd(block: number, timeframe: Timeframe): number {
  return (block + 1) * blockLength(timeframe);
}

/** Its last minute is saved, or a later one: Binance can miss the last minute itself. */
export function isBlockFinished(
  block: number,
  timeframe: Timeframe,
  newestOpenTime: number,
): boolean {
  return newestOpenTime >= blockEnd(block, timeframe) - MINUTE_MS;
}

/** What to ask for to get exactly this block, up to the newest minute we know of and not one saved since. */
export function blockRequest(
  block: number,
  timeframe: Timeframe,
  newestOpenTime: number,
): { until: number; count: number } {
  const { lengthMs, candlesPerBlock } = TIMEFRAME_RULES[timeframe];
  const until = Math.min(
    blockEnd(block, timeframe),
    newestOpenTime + MINUTE_MS,
  );
  const firstCandle = block * candlesPerBlock;
  return { until, count: Math.ceil(until / lengthMs) - firstCandle };
}

/** The blocks from the one holding `start` to the one holding `end`, without going past the history. */
export function blocksBetween(
  start: number,
  end: number,
  timeframe: Timeframe,
  { oldestOpenTime, newestOpenTime }: History,
): BlockRange {
  const oldestBlock = blockHolding(oldestOpenTime, timeframe);
  const newestBlock = blockHolding(newestOpenTime, timeframe);
  return {
    first: clamp(blockHolding(start, timeframe), oldestBlock, newestBlock),
    last: clamp(blockHolding(end, timeframe), oldestBlock, newestBlock),
  };
}

export function blockNumbers({ first, last }: BlockRange): number[] {
  return Array.from(
    { length: Math.max(0, last - first + 1) },
    (_empty, index) => first + index,
  );
}

export function lastBlockOf(run: CandleRun): number {
  return run.firstBlock + run.blocks.length - 1;
}

/** Whether the run holds the newest candle we knew of when it was loaded. */
export function reachesNewest(run: CandleRun, timeframe: Timeframe): boolean {
  return lastBlockOf(run) === blockHolding(run.loadedUntil, timeframe);
}

/** How many candles the run has from the one holding this time on. */
export function candlesFrom(
  run: CandleRun,
  time: number,
  timeframe: Timeframe,
): number {
  const { lengthMs } = TIMEFRAME_RULES[timeframe];
  return run.blocks.flat().filter(({ openTime }) => openTime + lengthMs > time)
    .length;
}

/** The part of the run that holds candles `first` to `last`, counted from the run's oldest one. */
export function keepCandles(
  run: CandleRun,
  first: number,
  last: number,
): CandleRun {
  let start = 0;
  const isKept = run.blocks.map((block) => {
    const end = start + block.length;
    const holdsAny = end > first && start <= last;
    start = end;
    return holdsAny;
  });
  return {
    ...run,
    firstBlock: run.firstBlock + Math.max(0, isKept.indexOf(true)),
    blocks: run.blocks.filter((_block, index) => isKept[index]),
  };
}

/** Replaces everything from the first of `newestCandles` on, which can reach into blocks the run didn't have yet. */
export function withNewestCandles(
  run: CandleRun,
  newestCandles: Candle[],
  timeframe: Timeframe,
  loadedUntil: number,
): CandleRun {
  const replacedFrom = newestCandles[0]?.openTime ?? Number.POSITIVE_INFINITY;
  const lastBlock = Math.max(
    lastBlockOf(run),
    blockHolding(newestCandles.at(-1)?.openTime ?? 0, timeframe),
  );
  const blocks = blockNumbers({ first: run.firstBlock, last: lastBlock }).map(
    (block) => {
      const loadedCandles = run.blocks[block - run.firstBlock] ?? [];
      return [
        ...loadedCandles.filter(({ openTime }) => openTime < replacedFrom),
        ...newestCandles.filter(
          ({ openTime }) => blockHolding(openTime, timeframe) === block,
        ),
      ];
    },
  );
  return { ...run, blocks, loadedUntil };
}

function blockLength(timeframe: Timeframe): number {
  const { lengthMs, candlesPerBlock } = TIMEFRAME_RULES[timeframe];
  return lengthMs * candlesPerBlock;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}
