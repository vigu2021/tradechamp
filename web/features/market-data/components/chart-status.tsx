"use client";

import type { ReactNode } from "react";

import type { CandleChart } from "@/features/market-data/chart/candle-chart";
import { formatDay } from "@/features/market-data/chart/time-format";
import {
  CenteredMessage,
  TryAgainButton,
} from "@/features/market-data/components/centered-message";
import { useChartValue } from "@/features/market-data/hooks";
import { pairName } from "@/features/market-data/instrument-names";
import { MINUTE_MS } from "@/features/market-data/timeframes";
import type { Instrument } from "@/features/market-data/types";
import { generalErrorMessage } from "@/lib/api/error-messages";
import type { Timeframe } from "@/lib/api/generated";

const LATE_AFTER_MS = 5 * MINUTE_MS;
const MINUTES_PER_HOUR = 60;
const HOURS_PER_DAY = 24;

type ChartStatusProps = {
  chart: CandleChart | null;
  instrument: Instrument;
  timeframe: Timeframe;
  /** When we last heard from the API. */
  checkedAt: number;
  isListFailing: boolean;
  isRemoved: boolean;
};

/** What the trader should know about the candles on screen: loading, failed, old, or the first there are. */
export function ChartStatus({
  chart,
  instrument,
  timeframe,
  checkedAt,
  isListFailing,
  isRemoved,
}: ChartStatusProps) {
  const status = useChartValue(chart, "status");
  const error = useChartValue(chart, "error");
  const isLoadingMoreFailed = useChartValue(chart, "isLoadingMoreFailed");
  const isUpdatingFailed = useChartValue(chart, "isUpdatingFailed");
  const isOldestVisible = useChartValue(chart, "isOldestVisible");
  const tryAgain = () => void chart?.tryAgain();

  if (!instrument.history) {
    return (
      <CenteredMessage>
        No candles yet for {pairName(instrument.symbol)}.
      </CenteredMessage>
    );
  }
  if (status === "failed") {
    return (
      <CenteredMessage>
        <span role="alert">{generalErrorMessage(error)}</span>
        <TryAgainButton onClick={tryAgain} />
      </CenteredMessage>
    );
  }

  const { oldestOpenTime, newestOpenTime } = instrument.history;
  const age = checkedAt - (newestOpenTime + MINUTE_MS);
  return (
    <>
      {/* The delay keeps a quick switch from flashing. */}
      <output
        className={`pointer-events-none absolute inset-0 z-10 grid place-items-center bg-page/70 transition-opacity ${status === "loading" ? "opacity-100 delay-300" : "opacity-0"}`}
      >
        {status === "loading" && "Loading..."}
      </output>
      <output className="pointer-events-none absolute right-32 bottom-(--free-strip) left-3 z-10 flex flex-col items-start gap-1.5 text-xs md:text-sm">
        {isOldestVisible && (
          <Note>History starts {formatDay(oldestOpenTime, timeframe)}</Note>
        )}
        {isRemoved && <Note>This coin is no longer updated.</Note>}
        {(isListFailing || isUpdatingFailed) && <Note>Not updating.</Note>}
        {age > LATE_AFTER_MS && <Note>Last candle {ageText(age)} ago</Note>}
        {isLoadingMoreFailed && (
          <Note>
            Couldn't load more candles.
            <TryAgainButton onClick={tryAgain} />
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

/** "3 minutes", "2 hours" or "5 days". */
function ageText(age: number): string {
  const minutes = Math.floor(age / MINUTE_MS);
  const hours = Math.floor(minutes / MINUTES_PER_HOUR);
  const days = Math.floor(hours / HOURS_PER_DAY);
  if (days > 0) {
    return countText(days, "day");
  }
  return hours > 0 ? countText(hours, "hour") : countText(minutes, "minute");
}

function countText(count: number, unit: string): string {
  return `${count} ${unit}${count === 1 ? "" : "s"}`;
}
