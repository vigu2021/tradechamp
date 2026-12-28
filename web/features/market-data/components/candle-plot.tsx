"use client";

import type { RefObject } from "react";

import type { CandleChart } from "@/features/market-data/chart/candle-chart";
import {
  formatChange,
  formatExactPrice,
  formatVolume,
} from "@/features/market-data/chart/price-format";
import { formatCandleTime } from "@/features/market-data/chart/time-format";
import { useChartValue } from "@/features/market-data/hooks";
import type { Candle, Instrument } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

type CandlePlotProps = {
  plotRef: RefObject<HTMLDivElement | null>;
  chart: CandleChart | null;
  /** The coin's full name. */
  name: string;
  timeframe: Timeframe;
  history: Instrument["history"];
};

/** Where the chart is drawn. To a screen reader it is a slider: the arrow keys go from candle to candle. */
export function CandlePlot({
  plotRef,
  chart,
  name,
  timeframe,
  history,
}: CandlePlotProps) {
  const candle = useChartValue(chart, "candleToRead");
  const decimals = useChartValue(chart, "priceDecimals");
  const drawnTimeframe = useChartValue(chart, "drawnTimeframe") ?? timeframe;

  return (
    <div
      ref={plotRef}
      role="slider"
      tabIndex={0}
      aria-label={`${name} candles, ${drawnTimeframe}`}
      aria-valuemin={history?.oldestOpenTime ?? 0}
      aria-valuemax={history?.newestOpenTime ?? 0}
      aria-valuenow={candle?.openTime ?? 0}
      aria-valuetext={
        candle ? spokenText(candle, drawnTimeframe, decimals) : "No candles"
      }
      className="absolute inset-0 focus-visible:-outline-offset-2"
    />
  );
}

function spokenText(
  { openTime, open, close, volume, exact }: Candle,
  timeframe: Timeframe,
  decimals: number,
): string {
  return [
    formatCandleTime(openTime, timeframe),
    `open ${formatExactPrice(exact.open, decimals)}`,
    `high ${formatExactPrice(exact.high, decimals)}`,
    `low ${formatExactPrice(exact.low, decimals)}`,
    `close ${formatExactPrice(exact.close, decimals)}`,
    `change ${formatChange(open, close)}`,
    `volume ${formatVolume(volume)}`,
  ].join(", ");
}
