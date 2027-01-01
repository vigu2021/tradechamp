import Link from "next/link";
import { useEffect } from "react";

import { LogoMark } from "@/components/layout/logo-mark";
import { TimeframeButtons } from "@/features/chart/components/top-bar/timeframe-buttons";
import type { CandleChart } from "@/features/chart/engine/candle-chart";
import { useChartValue, useNewestPrice } from "@/features/chart/hooks";
import { formatChange, formatExactPrice } from "@/features/chart/price-format";
import type { Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";
import { formatTradingPair, MARKET_NAMES } from "@/lib/coins";

type ChartTopBarProps = {
  chart: CandleChart | null;
  instrument: Instrument;
  timeframe: Timeframe;
  onTimeframe: (timeframe: Timeframe) => void;
  onOpenPicker: () => void;
  onOpenGoTo: () => void;
};

export function ChartTopBar({
  chart,
  instrument,
  timeframe,
  onTimeframe,
  onOpenPicker,
  onOpenGoTo,
}: ChartTopBarProps) {
  return (
    <header className="flex h-15 flex-none items-center gap-2 border-b border-line px-2.5 md:gap-4 md:px-4">
      <Link
        href="/home"
        aria-label="Home"
        className="hidden min-h-11 min-w-8 items-center rounded md:flex"
      >
        <LogoMark />
      </Link>
      <button
        type="button"
        onClick={onOpenPicker}
        className="flex min-h-11 items-center gap-2 rounded-lg px-2.5 text-lg font-semibold whitespace-nowrap hover:bg-raised"
      >
        {formatTradingPair(instrument)}
        <span className="text-[0.8125rem] font-medium text-soft">
          {MARKET_NAMES[instrument.market]}
        </span>
        <svg
          width="11"
          height="7"
          aria-hidden="true"
          className="fill-none stroke-soft stroke-2"
        >
          <path d="M1 1l4.5 4.5L10 1" />
        </svg>
      </button>
      <TimeframeButtons
        selected={timeframe}
        onSelect={onTimeframe}
        className="hidden gap-0.5 md:flex"
      />
      <LastPrice chart={chart} instrument={instrument} />
      {instrument.history && (
        <button
          type="button"
          onClick={onOpenGoTo}
          aria-label="Go to a date"
          className="flex min-h-11 min-w-11 items-center justify-center gap-2 rounded-lg px-2 text-soft hover:bg-raised md:ml-auto md:border md:border-line md:px-3"
        >
          <CalendarIcon />
          <span className="hidden lg:inline">Go to</span>
        </button>
      )}
    </header>
  );
}

/** On the page, and in the title of the browser tab. */
function LastPrice({
  chart,
  instrument,
}: {
  chart: CandleChart | null;
  instrument: Instrument;
}) {
  const decimals = useChartValue(chart, "priceDecimals");
  const newestPrice = useNewestPrice(chart, instrument);
  const priceText =
    newestPrice && formatExactPrice(newestPrice.price, decimals);
  const tradingPair = formatTradingPair(instrument);
  useEffect(() => {
    document.title = priceText ? `${priceText} ${tradingPair}` : tradingPair;
  }, [priceText, tradingPair]);

  if (!newestPrice) {
    return null;
  }

  const { price, price24hAgo, isLive } = newestPrice;
  const isUp = Number(price) >= Number(price24hAgo);
  return (
    <p className="ml-auto flex flex-wrap items-baseline justify-end gap-x-2 text-right leading-tight tabular-nums md:ml-0">
      <span className={`font-semibold md:text-lg ${isLive ? "" : "text-soft"}`}>
        {priceText}
      </span>
      {price24hAgo !== null && (
        <span
          className={`text-sm font-medium ${isUp ? "text-target" : "text-stop"}`}
        >
          {formatChange(Number(price24hAgo), Number(price))}{" "}
          <span className="hidden font-normal text-soft min-[22rem]:inline">
            24h
          </span>
        </span>
      )}
    </p>
  );
}

function CalendarIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 16 16"
      aria-hidden="true"
      className="fill-none stroke-current stroke-[1.4]"
    >
      <rect x="1.5" y="2.5" width="13" height="12" rx="2" />
      <path d="M1.5 6.5h13M5 1v3M11 1v3" />
    </svg>
  );
}
