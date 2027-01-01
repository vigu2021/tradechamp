"use client";

import type { MouseEvent, RefObject } from "react";
import type { MenuPlace } from "@/features/chart/components/plot/chart-menu";
import type { CandleChart } from "@/features/chart/engine/candle-chart";
import { useChartValue } from "@/features/chart/hooks";
import {
  formatChange,
  formatExactPrice,
  formatVolume,
} from "@/features/chart/price-format";
import { formatCandleTime } from "@/features/chart/time-format";
import type { Candle } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

type CandlePlotProps = {
  plotRef: RefObject<HTMLDivElement | null>;
  chart: CandleChart | null;
  /** The coin's full name. */
  name: string;
  timeframe: Timeframe;
  onOpenMenu: (place: MenuPlace) => void;
};

/** Where the chart is drawn. To a screen reader it is a picture, described by the candle to read. */
export function CandlePlot({
  plotRef,
  chart,
  name,
  timeframe,
  onOpenMenu,
}: CandlePlotProps) {
  const candle = useChartValue(chart, "candleToRead");
  const decimals = useChartValue(chart, "priceDecimals");
  const drawnTimeframe = useChartValue(chart, "drawnTimeframe") ?? timeframe;
  function openMenu(event: MouseEvent<HTMLDivElement>) {
    // A long press reads a candle's values.
    const { nativeEvent } = event;
    const isLongPress =
      nativeEvent instanceof PointerEvent &&
      nativeEvent.pointerType === "touch";
    event.preventDefault();
    if (!isLongPress) {
      onOpenMenu({ x: event.clientX, y: event.clientY });
    }
  }

  return (
    <div
      ref={plotRef}
      onContextMenu={openMenu}
      role="img"
      aria-label={`${name} candles, ${drawnTimeframe}`}
      aria-description={
        candle ? spokenText(candle, drawnTimeframe, decimals) : "No candles"
      }
      className="absolute inset-0"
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
