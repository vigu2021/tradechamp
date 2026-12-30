"use client";

import type { ReactNode } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { LoadingMark } from "@/components/layout/loading-mark";
import { CenteredMessage } from "@/features/market-data/chart/components/centered-message";
import type { CandleChart } from "@/features/market-data/chart/engine/candle-chart";
import { useChartValue } from "@/features/market-data/chart/hooks";
import { formatDay } from "@/features/market-data/chart/time-format";
import { formatTradingPair } from "@/features/market-data/instrument-names";
import type { Instrument } from "@/features/market-data/types";
import { generalErrorMessage } from "@/lib/api/error-messages";
import type { Timeframe } from "@/lib/api/generated";

type ChartStatusProps = {
  chart: CandleChart | null;
  instrument: Instrument;
  timeframe: Timeframe;
  isListFailing: boolean;
  isRemoved: boolean;
};

/** What the trader should know about the candles on screen: loading, failed, or the first there are. */
export function ChartStatus({
  chart,
  instrument,
  timeframe,
  isListFailing,
  isRemoved,
}: ChartStatusProps) {
  const status = useChartValue(chart, "status");
  const chartError = useChartValue(chart, "chartError");
  const isLoadingMoreFailed = useChartValue(chart, "isLoadingMoreFailed");
  const isUpdatingFailed = useChartValue(chart, "isUpdatingFailed");
  const isOldestVisible = useChartValue(chart, "isOldestVisible");
  const tryAgain = () => void chart?.tryAgain();

  if (isRemoved && (status === "failed" || !instrument.history)) {
    return <CenteredMessage>We no longer have this coin.</CenteredMessage>;
  }
  if (!instrument.history) {
    return (
      <CenteredMessage>
        No candles yet for {formatTradingPair(instrument)}.
      </CenteredMessage>
    );
  }
  if (status === "failed") {
    return (
      <CenteredMessage>
        <span role="alert">{generalErrorMessage(chartError)}</span>
        <TryAgainButton onClick={tryAgain} />
      </CenteredMessage>
    );
  }

  const { oldestOpenTime } = instrument.history;
  return (
    <>
      {/* The delay keeps a quick switch from flashing. */}
      <output
        className={`pointer-events-none absolute inset-0 z-10 grid place-items-center bg-page/70 transition-opacity ${status === "loading" ? "opacity-100 delay-300" : "opacity-0"}`}
      >
        {status === "loading" && <LoadingMark />}
      </output>
      <output className="pointer-events-none absolute right-32 bottom-(--free-strip) left-3 z-10 flex flex-col items-start gap-1.5 text-xs md:text-sm">
        {isOldestVisible && (
          <Note>History starts {formatDay(oldestOpenTime, timeframe)}</Note>
        )}
        {isRemoved && <Note>This coin is no longer updated.</Note>}
        {(isListFailing || isUpdatingFailed) && <Note>Not updating.</Note>}
        {isLoadingMoreFailed && (
          <Note>
            Couldn't load more candles.
            {!isRemoved && <TryAgainButton onClick={tryAgain} />}
          </Note>
        )}
      </output>
    </>
  );
}

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-center rounded-lg bg-panel/90 px-2.5 py-1 text-soft">
      {children}
    </p>
  );
}
