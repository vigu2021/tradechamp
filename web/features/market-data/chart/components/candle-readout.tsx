"use client";

import type { CandleChart } from "@/features/market-data/chart/engine/candle-chart";
import { useChartValue } from "@/features/market-data/chart/hooks";
import {
  formatChange,
  formatExactPrice,
  formatVolume,
} from "@/features/market-data/chart/price-format";
import { formatCandleTime } from "@/features/market-data/chart/time-format";
import type { Timeframe } from "@/lib/api/generated";

type CandleReadoutProps = { chart: CandleChart | null; timeframe: Timeframe };

/** The exact values of one candle, over the top left of the chart. */
export function CandleReadout({ chart, timeframe }: CandleReadoutProps) {
  const candle = useChartValue(chart, "candleToRead");
  const decimals = useChartValue(chart, "priceDecimals");
  const drawnTimeframe = useChartValue(chart, "drawnTimeframe") ?? timeframe;
  if (!candle) {
    return null;
  }

  const { openTime, open, close, volume, exact } = candle;
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute top-2.5 right-24 left-3 z-10 flex flex-wrap gap-x-2 gap-y-0.5 text-[0.6875rem] text-soft tabular-nums min-[24rem]:gap-x-3 min-[24rem]:text-xs sm:text-[0.8125rem]"
    >
      <span>{formatCandleTime(openTime, drawnTimeframe)}</span>
      <Value name="O" text={formatExactPrice(exact.open, decimals)} />
      <Value name="H" text={formatExactPrice(exact.high, decimals)} />
      <Value name="L" text={formatExactPrice(exact.low, decimals)} />
      <Value name="C" text={formatExactPrice(exact.close, decimals)} />
      <span className={close >= open ? "text-target" : "text-stop"}>
        {formatChange(open, close)}
      </span>
      <Value name="Vol" text={formatVolume(volume)} />
    </div>
  );
}

function Value({ name, text }: { name: string; text: string }) {
  return (
    <span>
      {name} <b className="font-medium text-ink">{text}</b>
    </span>
  );
}
