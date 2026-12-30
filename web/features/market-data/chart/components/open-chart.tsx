"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { ChartTarget } from "@/features/market-data/chart/chart-address";
import { CandlePlot } from "@/features/market-data/chart/components/candle-plot";
import { CandleReadout } from "@/features/market-data/chart/components/candle-readout";
import {
  ChartMenu,
  type MenuPlace,
} from "@/features/market-data/chart/components/chart-menu";
import { ChartStatus } from "@/features/market-data/chart/components/chart-status";
import { ChartTopBar } from "@/features/market-data/chart/components/chart-top-bar";
import {
  type ChosenDays,
  GoToDialog,
} from "@/features/market-data/chart/components/go-to-dialog";
import { InstrumentPicker } from "@/features/market-data/chart/components/instrument-picker";
import { TimeframeButtons } from "@/features/market-data/chart/components/timeframe-buttons";
import { goToPeriod } from "@/features/market-data/chart/go-to-period";
import {
  useCandleChart,
  useChartAddress,
  useChartValue,
} from "@/features/market-data/chart/hooks";
import { formatExactPrice } from "@/features/market-data/chart/price-format";
import { TIMEFRAMES } from "@/features/market-data/chart/timeframes";
import {
  formatTradingPair,
  formatTradingPairAndMarket,
} from "@/features/market-data/instrument-names";
import type { Instrument } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

type OpenChartProps = {
  target: ChartTarget;
  /** The address the target was read from. */
  search: string;
  instruments: Instrument[];
  isListFailing: boolean;
  isRemoved: boolean;
};

export function OpenChart({
  target,
  search,
  instruments,
  isListFailing,
  isRemoved,
}: OpenChartProps) {
  const { instrument, timeframe } = target;
  const plotRef = useRef<HTMLDivElement>(null);
  const chart = useCandleChart(plotRef);
  const open = useChartAddress(chart, target, search);
  const [openDialog, setOpenDialog] = useState<"coins" | "go to" | null>(null);
  const [menuPlace, setMenuPlace] = useState<MenuPlace | null>(null);
  const status = useChartValue(chart, "status");
  const isNewestVisible = useChartValue(chart, "isNewestVisible");
  const priceDecimals = useChartValue(chart, "priceDecimals");

  function openTimeframe(newTimeframe: Timeframe) {
    if (chart) {
      const leftEdgeNow = chart.currentLeftEdgeTime;
      open(
        { instrument, timeframe: newTimeframe, leftEdgeTime: leftEdgeNow },
        "same step",
      );
    }
  }

  function openInstrument(newInstrument: Instrument) {
    if (chart) {
      const leftEdgeNow = chart.currentLeftEdgeTime;
      open(
        { instrument: newInstrument, timeframe, leftEdgeTime: leftEdgeNow },
        "new step for Back",
      );
    }
  }

  function goTo(days: ChosenDays) {
    const period = chart && goToPeriod(days, timeframe, chart.width);
    if (period) {
      open({ instrument, ...period, canLeaveSpace: true }, "new step for Back");
    }
  }

  function resetChart() {
    setMenuPlace(null);
    open(
      { instrument, timeframe, leftEdgeTime: null, hasNormalZoom: true },
      "same step",
    );
  }

  useEffect(() => void chart?.refresh(instrument), [chart, instrument]);

  const handleKey = useEffectEvent((event: KeyboardEvent) => {
    if (isResetShortcut(event) && !openDialog) {
      event.preventDefault();
      resetChart();
      return;
    }

    const isForChart =
      event.target === document.body || event.target === plotRef.current;
    if (!isForChart || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }

    const timeframeOfKey = TIMEFRAMES[Number(event.key) - 1];
    if (timeframeOfKey) {
      openTimeframe(timeframeOfKey);
    } else if (event.key === "/") {
      setOpenDialog("coins");
    } else if (!chart?.handleKey(event.key)) {
      return;
    }
    event.preventDefault();
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => handleKey(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  const { lastPrice } = instrument;
  const tradingPair = formatTradingPair(instrument);
  useEffect(() => {
    const price =
      lastPrice === null ? "" : formatExactPrice(lastPrice, priceDecimals);
    document.title = `${price} ${tradingPair}`.trim();
  }, [lastPrice, priceDecimals, tradingPair]);

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <h1 className="sr-only">
        {formatTradingPairAndMarket(instrument)} chart
      </h1>
      <ChartTopBar
        chart={chart}
        instrument={instrument}
        timeframe={timeframe}
        onTimeframe={openTimeframe}
        onOpenPicker={() => setOpenDialog("coins")}
        onOpenGoTo={() => setOpenDialog("go to")}
      />
      {/* The strip `ChartCanvas` leaves free starts above the time axis and the volume, which takes 18%. */}
      <main className="relative min-h-0 flex-1 [--free-strip:calc(18%+1.6rem)]">
        <CandlePlot
          plotRef={plotRef}
          chart={chart}
          name={formatTradingPairAndMarket(instrument)}
          timeframe={timeframe}
          history={instrument.history}
          onOpenMenu={setMenuPlace}
        />
        <CandleReadout chart={chart} timeframe={timeframe} />
        <ChartStatus
          chart={chart}
          instrument={instrument}
          timeframe={timeframe}
          isListFailing={isListFailing}
          isRemoved={isRemoved}
        />
        {/* Touch screens only: they have no right click for "Reset chart". */}
        {status === "ready" && !isNewestVisible && (
          <button
            type="button"
            aria-label="Newest candle"
            onClick={() =>
              open({ instrument, timeframe, leftEdgeTime: null }, "same step")
            }
            className="absolute right-20 bottom-(--free-strip) z-10 hidden size-11 place-items-center rounded-full bg-raised text-2xl leading-none shadow-lg pointer-coarse:grid"
          >
            »
          </button>
        )}
      </main>
      <TimeframeButtons
        selected={timeframe}
        onSelect={openTimeframe}
        className="flex flex-none border-t border-line px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] md:hidden"
      />
      {menuPlace && (
        <ChartMenu
          place={menuPlace}
          onReset={resetChart}
          onClose={() => setMenuPlace(null)}
        />
      )}
      {openDialog === "coins" && (
        <InstrumentPicker
          instruments={instruments}
          selected={instrument}
          onSelect={openInstrument}
          onClose={() => setOpenDialog(null)}
        />
      )}
      {openDialog === "go to" && instrument.history && (
        <GoToDialog
          history={instrument.history}
          timeframe={timeframe}
          firstVisibleTime={chart?.firstVisibleTime ?? null}
          onGo={goTo}
          onClose={() => setOpenDialog(null)}
        />
      )}
    </div>
  );
}

/** By its place on the keyboard: on a Mac, Alt changes the letter. */
function isResetShortcut(event: KeyboardEvent): boolean {
  return (
    event.code === "KeyR" &&
    event.altKey &&
    !event.ctrlKey &&
    !event.metaKey &&
    !event.shiftKey
  );
}
