"use client";

import { useRef } from "react";

import { CANDLES_TO_TARGET } from "@/components/example-signal/candles";
import { ExampleCaption } from "@/components/example-signal/example-caption";
import { ExampleChart } from "@/components/example-signal/example-chart";
import { momentAt } from "@/components/example-signal/timeline";
import { useExampleClock } from "@/components/example-signal/use-example-clock";

/** The landing page's graph, playing until the target is hit, with a line under it saying what it is. */
export function ExamplePanel() {
  const panelRef = useRef<HTMLDivElement>(null);
  const moment = momentAt(
    useExampleClock({ oncePerTab: false, panelRef }),
    CANDLES_TO_TARGET,
  );

  return (
    <>
      <div
        ref={panelRef}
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
      <ExampleCaption moment={moment} />
    </>
  );
}
