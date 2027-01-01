"use client";

import type { KeyboardEvent, MouseEvent, RefObject } from "react";
import type { MenuPlace } from "@/features/chart/components/plot/chart-menu";
import type { CandleChart } from "@/features/chart/engine/candle-chart";
import { useChartValue } from "@/features/chart/hooks";
import {
  formatChange,
  formatExactPrice,
  formatVolume,
} from "@/features/chart/price-format";
import { formatCandleTime } from "@/features/chart/time-format";
import { candleStart } from "@/features/chart/timeframes";
import type { Candle, Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

type CandlePlotProps = {
  plotRef: RefObject<HTMLDivElement | null>;
  chart: CandleChart | null;
  /** The coin's full name. */
  name: string;
  timeframe: Timeframe;
  history: Instrument["history"];
  onOpenMenu: (place: MenuPlace) => void;
};

/** Where the chart is drawn. To a screen reader it is a slider: the arrow keys go from candle to candle. */
export function CandlePlot({
  plotRef,
  chart,
  name,
  timeframe,
  history,
  onOpenMenu,
}: CandlePlotProps) {
  const candle = useChartValue(chart, "candleToRead");
  const decimals = useChartValue(chart, "priceDecimals");
  const drawnTimeframe = useChartValue(chart, "drawnTimeframe") ?? timeframe;
  const oldestCandleTime = candleStart(
    history?.oldestOpenTime ?? 0,
    drawnTimeframe,
  );
  const newestLoadedTime = useChartValue(chart, "newestCandleTime") ?? 0;
  // The live candle can be newer than anything saved.
  const newestCandleTime = Math.max(
    candleStart(history?.newestOpenTime ?? 0, drawnTimeframe),
    newestLoadedTime,
  );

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

  function moveWithKey(event: KeyboardEvent<HTMLDivElement>) {
    const isForBrowser = event.ctrlKey || event.metaKey || event.altKey;
    if (!isForBrowser && chart?.handleKey(event.key)) {
      event.preventDefault();
    }
  }

  return (
    <div
      ref={plotRef}
      onContextMenu={openMenu}
      onKeyDown={moveWithKey}
      role="slider"
      tabIndex={0}
      aria-label={`${name} candles, ${drawnTimeframe}`}
      aria-valuemin={oldestCandleTime}
      aria-valuemax={newestCandleTime}
      aria-valuenow={candle?.openTime ?? newestCandleTime}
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
