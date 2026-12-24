"use client";

import { CANDLES_TO_TARGET } from "@/components/example-signal/candles";
import { ExampleChart } from "@/components/example-signal/example-chart";
import { ExampleStatus } from "@/components/example-signal/example-status";
import { momentAt } from "@/components/example-signal/timeline";
import { useExampleClock } from "@/components/example-signal/use-example-clock";

/** The landing page's graph, playing until the target is hit, with a line under it saying what it is. */
export function ExamplePanel() {
  const moment = momentAt(
    useExampleClock({ oncePerTab: false }),
    CANDLES_TO_TARGET,
  );

  return (
    <>
      <div
        role="img"
        aria-label="Example chart of BTC/USDT, one hour per candle. Price moves sideways, then closes above its range at 90,000. That is the entry, with a stop at 88,800 and a target at 92,400. Price then reaches the target."
        className="relative min-h-80 flex-1 md:min-h-105"
      >
        <ExampleChart
          moment={moment}
          candlesAfterCount={CANDLES_TO_TARGET.length}
          place="landing"
        />
      </div>
      <div
        aria-hidden="true"
        className="flex items-baseline justify-between gap-5 border-t border-line px-6 pt-3.5 pb-5 md:px-gutter"
      >
        <div className="flex flex-wrap items-baseline gap-x-3 md:gap-x-6">
          <p className="text-sm text-soft sm:text-[0.9375rem]">
            <b className="text-lg font-semibold tracking-tight text-ink">
              BTC/USDT
            </b>{" "}
            Spot long, range breakout, 1h
          </p>
          <ExampleStatus moment={moment} />
        </div>
        <p className="text-sm whitespace-nowrap text-soft sm:text-[0.9375rem]">
          Example data
        </p>
      </div>
    </>
  );
}
