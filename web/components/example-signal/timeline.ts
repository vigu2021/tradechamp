import {
  CANDLES_BEFORE_ENTRY,
  type Candle,
  ENTRY,
  TARGET,
} from "@/components/example-signal/candles";

/** What the example shows at one moment of its animation. */
export type Moment = {
  /** Seconds since the animation started. */
  clock: number;
  status: "watching" | "open" | "target";
  candlesBefore: readonly Candle[];
  candlesAfter: readonly Candle[];
  /** The price on the tag and the ticket. */
  price: number;
};

/** The candles that form while you watch. The ones before them are there from the start. */
const LIVE_COUNT = 5;
const SECONDS_PER_LIVE_CANDLE = 0.3;
/** The candle that breaks out takes its time. */
const BREAKOUT_STARTS_AT = (LIVE_COUNT - 1) * SECONDS_PER_LIVE_CANDLE;
const BREAKOUT_SECONDS = 0.8;
export const OPENS_AT = BREAKOUT_STARTS_AT + BREAKOUT_SECONDS;

const RUN_STARTS_AT = OPENS_AT + 0.5;
const RUN_SECONDS = 2;
/** How far the price tag trails behind the candles, and so how long it needs to catch up at the end. */
const TAG_DELAY_SECONDS = 0.45;
const TAG_SAMPLES = 9;
export const ENDS_AT = RUN_STARTS_AT + RUN_SECONDS + TAG_DELAY_SECONDS;

/** What to show at `clock`, for a trade that goes on with `candlesAfterEntry`. */
export function momentAt(
  clock: number,
  candlesAfterEntry: readonly Candle[],
): Moment {
  return {
    clock,
    status: statusAt(clock, candlesAfterEntry),
    ...candlesAt(clock, candlesAfterEntry),
    price: tagPriceAt(clock, candlesAfterEntry),
  };
}

function statusAt(
  clock: number,
  candlesAfterEntry: readonly Candle[],
): Moment["status"] {
  if (clock < OPENS_AT) {
    return "watching";
  }
  const endsAtTarget = candlesAfterEntry.at(-1)?.[3] === TARGET;
  return clock >= ENDS_AT && endsAtTarget ? "target" : "open";
}

function candlesAt(clock: number, candlesAfterEntry: readonly Candle[]) {
  return {
    candlesBefore: [
      ...CANDLES_BEFORE_ENTRY.slice(0, -LIVE_COUNT),
      ...formedSoFar(
        CANDLES_BEFORE_ENTRY.slice(-LIVE_COUNT, -1),
        clock,
        SECONDS_PER_LIVE_CANDLE,
      ),
      ...formedSoFar(
        CANDLES_BEFORE_ENTRY.slice(-1),
        clock - BREAKOUT_STARTS_AT,
        BREAKOUT_SECONDS,
      ),
    ],
    candlesAfter: formedSoFar(
      candlesAfterEntry,
      clock - RUN_STARTS_AT,
      RUN_SECONDS / candlesAfterEntry.length,
    ),
  };
}

/** The average of the last moments' prices, so the tag glides instead of jumping with every candle. */
function tagPriceAt(
  clock: number,
  candlesAfterEntry: readonly Candle[],
): number {
  let total = 0;
  for (let sample = 0; sample < TAG_SAMPLES; sample++) {
    const earlier = clock - (sample / TAG_SAMPLES) * TAG_DELAY_SECONDS;
    const { candlesBefore, candlesAfter } = candlesAt(
      earlier,
      candlesAfterEntry,
    );
    const lastCandle = candlesAfter.at(-1) ?? candlesBefore.at(-1);
    total += lastCandle?.[3] ?? ENTRY;
  }
  return total / TAG_SAMPLES;
}

/** The candles that have started forming, one after the other. The last one may be only partly there. */
function formedSoFar(
  candles: readonly Candle[],
  seconds: number,
  secondsPerCandle: number,
): Candle[] {
  const startedCount = Math.max(0, Math.ceil(seconds / secondsPerCandle));
  return candles
    .slice(0, startedCount)
    .map((candle, index) =>
      partOf(candle, Math.min(1, seconds / secondsPerCandle - index)),
    );
}

/** The candle when only `part` of its hour (0 to 1) has passed. It only ever grows, so nothing shakes. */
function partOf(candle: Candle, part: number): Candle {
  if (part === 1) {
    return candle;
  }
  const [open, high, low, close] = candle;
  const grown = part * part * (3 - 2 * part);
  const now = open + (close - open) * grown;
  return [
    open,
    Math.max(open, now) + (high - Math.max(open, close)) * grown,
    Math.min(open, now) - (Math.min(open, close) - low) * grown,
    now,
  ];
}
