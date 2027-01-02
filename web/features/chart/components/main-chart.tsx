import { useEffect, useRef, useState } from "react";
import {
  type ChartTarget,
  currentAddressText,
  writeAddress,
} from "@/features/chart/chart-address";
import { GoToDialog } from "@/features/chart/components/dialogs/go-to-dialog";
import { InstrumentPicker } from "@/features/chart/components/dialogs/instrument-picker";
import { ShortcutsDialog } from "@/features/chart/components/dialogs/shortcuts-dialog";
import { CandlePlot } from "@/features/chart/components/plot/candle-plot";
import { CandleReadout } from "@/features/chart/components/plot/candle-readout";
import {
  ChartMenu,
  type MenuPlace,
} from "@/features/chart/components/plot/chart-menu";
import { ChartStatus } from "@/features/chart/components/plot/chart-status";
import { ChartTopBar } from "@/features/chart/components/top-bar/chart-top-bar";
import { TimeframeButtons } from "@/features/chart/components/top-bar/timeframe-buttons";
import {
  useCandleChart,
  useChartValue,
  useShortcuts,
} from "@/features/chart/hooks";
import type { ChartActions } from "@/features/chart/shortcuts";
import { startOfDay } from "@/features/chart/time-format";
import type { Instrument } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";
import { formatTradingPairAndMarket } from "@/lib/coins";

type MainChartProps = {
  target: ChartTarget;
  instruments: Instrument[];
  isListFailing: boolean;
};

export function MainChart({
  target,
  instruments,
  isListFailing,
}: MainChartProps) {
  const { instrument, timeframe } = target;
  const plotRef = useRef<HTMLDivElement>(null);
  const chart = useCandleChart(plotRef);
  const [openDialog, setOpenDialog] = useState<
    "coins" | "go to" | "shortcuts" | null
  >(null);
  const [menuPlace, setMenuPlace] = useState<MenuPlace | null>(null);
  const status = useChartValue(chart, "status");
  const isNewestVisible = useChartValue(chart, "isNewestVisible");

  function openTimeframe(newTimeframe: Timeframe) {
    writeAddress({ instrument, timeframe: newTimeframe }, "replace");
  }

  function openInstrument(newInstrument: Instrument) {
    writeAddress({ instrument: newInstrument, timeframe }, "push");
  }

  function goTo(day: string) {
    const leftEdgeTime = startOfDay(day, timeframe);
    if (leftEdgeTime !== null) {
      void chart?.show({
        instrument,
        timeframe,
        leftEdgeTime,
        canLeaveSpace: true,
      });
    }
  }

  function goToNewest() {
    void chart?.goToNewest();
  }

  function resetChart() {
    // Without candles there is nothing to reset, and the date for the next coin would be lost.
    if (instrument.history) {
      void chart?.show({
        instrument,
        timeframe,
        leftEdgeTime: null,
        hasNormalZoom: true,
      });
    }
  }

  function openGoTo() {
    if (instrument.history) {
      setOpenDialog("go to");
    }
  }

  const actions: ChartActions = {
    openTimeframe,
    openPicker: () => setOpenDialog("coins"),
    openGoTo,
    openShortcuts: () => setOpenDialog("shortcuts"),
    resetChart,
    goToNewest,
    move: (screenShare) => chart?.move(screenShare),
    zoom: (direction) => chart?.zoom(direction),
  };
  useShortcuts(actions);

  // `target` is new after every change of the address or the coin list. `show` does nothing if the chart is on it already.
  useEffect(() => {
    const isPageLeft = currentAddressText() === null;
    if (chart && !isPageLeft) {
      writeAddress(target, "replace");
      void chart.show({ ...target, leftEdgeTime: chart.currentLeftEdgeTime });
    }
  }, [chart, target]);

  useEffect(() => {
    const isPageLeft = currentAddressText() === null;
    if (!isPageLeft) {
      void chart?.refresh(instrument);
    }
  }, [chart, instrument]);

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <h1 className="sr-only">
        {formatTradingPairAndMarket(instrument)} chart
      </h1>
      <ChartTopBar
        chart={chart}
        instrument={instrument}
        timeframe={timeframe}
        onTimeframe={actions.openTimeframe}
        onOpenPicker={actions.openPicker}
        onOpenGoTo={actions.openGoTo}
      />
      {/* The strip `ChartCanvas` leaves free starts above the time axis and the volume, which takes 18%. */}
      <main className="relative min-h-0 flex-1 [--free-strip:calc(18%+1.6rem)]">
        <CandlePlot
          plotRef={plotRef}
          chart={chart}
          name={formatTradingPairAndMarket(instrument)}
          timeframe={timeframe}
          onOpenMenu={setMenuPlace}
        />
        <CandleReadout chart={chart} timeframe={timeframe} />
        <ChartStatus
          chart={chart}
          instrument={instrument}
          timeframe={timeframe}
          isListFailing={isListFailing}
        />
        {/* Touch screens only: they have no right click for "Reset chart". */}
        {status === "ready" && !isNewestVisible && (
          <button
            type="button"
            aria-label="Newest candle"
            onClick={actions.goToNewest}
            className="absolute right-20 bottom-(--free-strip) z-10 hidden size-11 place-items-center rounded-full bg-raised text-2xl leading-none shadow-lg pointer-coarse:grid"
          >
            »
          </button>
        )}
      </main>
      <TimeframeButtons
        selected={timeframe}
        onSelect={actions.openTimeframe}
        className="flex flex-none border-t border-line px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] md:hidden"
      />
      {menuPlace && (
        <ChartMenu
          place={menuPlace}
          actions={actions}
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
      {openDialog === "shortcuts" && (
        <ShortcutsDialog onClose={() => setOpenDialog(null)} />
      )}
    </div>
  );
}
