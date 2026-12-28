"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

import type { ChartView } from "@/features/market-data/chart/candle-chart";
import { goToPeriod } from "@/features/market-data/chart/go-to-period";
import { formatExactPrice } from "@/features/market-data/chart/price-format";
import {
  type ChartTarget,
  writeAddress,
} from "@/features/market-data/chart-address";
import { CandlePlot } from "@/features/market-data/components/candle-plot";
import { CandleReadout } from "@/features/market-data/components/candle-readout";
import {
  ChartMenu,
  type MenuPlace,
} from "@/features/market-data/components/chart-menu";
import { ChartStatus } from "@/features/market-data/components/chart-status";
import { ChartTopBar } from "@/features/market-data/components/chart-top-bar";
import {
  type ChosenDays,
  GoToDialog,
} from "@/features/market-data/components/go-to-dialog";
import { InstrumentPicker } from "@/features/market-data/components/instrument-picker";
import { TimeframeButtons } from "@/features/market-data/components/timeframe-buttons";
import { useCandleChart, useChartValue } from "@/features/market-data/hooks";
import { fullName, pairName } from "@/features/market-data/instrument-names";
import { TIMEFRAMES } from "@/features/market-data/timeframes";
import type { Instrument } from "@/features/market-data/types";
import type { Timeframe } from "@/lib/api/generated";

type OpenChartProps = {
  target: ChartTarget;
  instruments: Instrument[];
  /** When we last heard from the API. */
  checkedAt: number;
  isListFailing: boolean;
  isRemoved: boolean;
};

export function OpenChart({
  target,
  instruments,
  checkedAt,
  isListFailing,
  isRemoved,
}: OpenChartProps) {
  const { instrument, timeframe, leftEdgeTime } = target;
  const plotRef = useRef<HTMLDivElement>(null);
  const chart = useCandleChart(plotRef);
  const writtenAddress = useRef<string | null>(null);
  const [openDialog, setOpenDialog] = useState<"coins" | "go to" | null>(null);
  const [menuPlace, setMenuPlace] = useState<MenuPlace | null>(null);
  const status = useChartValue(chart, "status");
  const isNewestVisible = useChartValue(chart, "isNewestVisible");
  const restingLeftEdgeTime = useChartValue(chart, "restingLeftEdgeTime");
  const priceDecimals = useChartValue(chart, "priceDecimals");

  function write(view: ChartView, step: "new step for Back" | "same step") {
    writeAddress(view, step);
    writtenAddress.current = window.location.search;
  }

  /** Shows it at once. The address follows, and brings the chart back here on Back or a reload. */
  function open(view: ChartView, step: "new step for Back" | "same step") {
    write(view, step);
    void chart?.show(view);
  }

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

  // The address changed.
  const showTarget = useEffectEvent((view: Omit<ChartView, "instrument">) => {
    // Next.js can report our own change late, when the chart has already moved on.
    const isOwnChange = window.location.search === writtenAddress.current;
    if (!chart?.shownView || !isOwnChange) {
      open({ instrument, ...view }, "same step");
    }
  });
  useEffect(() => {
    if (chart && instrument.id) {
      showTarget({ timeframe, leftEdgeTime });
    }
  }, [chart, instrument.id, timeframe, leftEdgeTime]);

  // The coin got its first candles.
  const hasCandles = instrument.history !== null;
  const showFirstCandles = useEffectEvent(() => {
    if (!chart?.shownView) {
      open(target, "same step");
    }
  });
  useEffect(() => {
    if (chart && hasCandles) {
      showFirstCandles();
    }
  }, [chart, hasCandles]);

  useEffect(() => void chart?.refresh(instrument), [chart, instrument]);

  // The chart shows something else, or was moved and now stands still.
  const writeShown = useEffectEvent((leftEdge: number | null) => {
    const shownView = chart?.shownView;
    // After Back, the address already belongs to another view, which the chart is about to show.
    const isAddressOurs = window.location.search === writtenAddress.current;
    if (shownView && isAddressOurs) {
      write({ ...shownView, leftEdgeTime: leftEdge }, "same step");
    }
  });
  useEffect(() => {
    if (status === "ready") {
      writeShown(restingLeftEdgeTime);
    }
  }, [status, restingLeftEdgeTime]);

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

  const { lastPrice, symbol } = instrument;
  useEffect(() => {
    const price =
      lastPrice === null ? "" : formatExactPrice(lastPrice, priceDecimals);
    document.title = `${price} ${pairName(symbol)}`.trim();
  }, [lastPrice, priceDecimals, symbol]);

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <h1 className="sr-only">{fullName(instrument)} chart</h1>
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
          name={fullName(instrument)}
          timeframe={timeframe}
          history={instrument.history}
          onOpenMenu={setMenuPlace}
        />
        <CandleReadout chart={chart} timeframe={timeframe} />
        <ChartStatus
          chart={chart}
          instrument={instrument}
          timeframe={timeframe}
          checkedAt={checkedAt}
          isListFailing={isListFailing}
          isRemoved={isRemoved}
        />
        {status === "ready" && !isNewestVisible && (
          <button
            type="button"
            onClick={() =>
              open({ instrument, timeframe, leftEdgeTime: null }, "same step")
            }
            className="absolute right-20 bottom-(--free-strip) z-10 min-h-11 min-w-11 rounded-full bg-raised font-medium md:px-4 shadow-lg hover:bg-edge"
          >
            <span className="max-md:sr-only">Latest</span> →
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
