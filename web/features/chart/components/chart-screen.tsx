"use client";

import { useEffect, useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import {
  DEFAULT_TIMEFRAME,
  findChart,
  loadLastAddress,
  readAddress,
  writeAddress,
} from "@/features/chart/chart-address";
import { CenteredMessage } from "@/features/chart/components/centered-message";
import { ChartLoading } from "@/features/chart/components/chart-loading";
import { InstrumentPicker } from "@/features/chart/components/dialogs/instrument-picker";
import { OpenChart } from "@/features/chart/components/open-chart";
import { useChartSearch, useInstruments } from "@/features/chart/hooks";
import type { Instrument } from "@/features/chart/types";
import { generalErrorMessage } from "@/lib/api/error-messages";
import type { Timeframe } from "@/lib/api/generated";

/** The whole chart page. The address says what it shows, so reload, Back and a sent link all work. */
export function ChartScreen() {
  const instruments = useInstruments();
  const search = useChartSearch();

  if (!instruments.data) {
    return instruments.isError ? (
      <main className="relative h-dvh">
        <CenteredMessage>
          <span role="alert">{generalErrorMessage(instruments.error)}</span>
          <TryAgainButton onClick={() => void instruments.refetch()} />
        </CenteredMessage>
      </main>
    ) : (
      <ChartLoading />
    );
  }

  const currentAddress = readAddress(new URLSearchParams(search));
  const target = findChart(currentAddress, instruments.data, loadLastAddress());
  if (target) {
    return (
      <OpenChart
        target={target}
        search={search}
        instruments={instruments.data}
        isListFailing={instruments.isError}
      />
    );
  }
  if (instruments.data.length === 0) {
    return (
      <main className="relative h-dvh">
        <CenteredMessage>No coins yet.</CenteredMessage>
      </main>
    );
  }
  return (
    <UnknownCoin
      instruments={instruments.data}
      timeframe={currentAddress.timeframe ?? DEFAULT_TIMEFRAME}
    />
  );
}

type UnknownCoinProps = { instruments: Instrument[]; timeframe: Timeframe };

function UnknownCoin({ instruments, timeframe }: UnknownCoinProps) {
  const [isPickerOpen, setIsPickerOpen] = useState(true);

  // It can still have the price of the chart that was here, if its coin was removed.
  useEffect(() => {
    document.title = "Chart | Tradechamp";
  }, []);

  function open(instrument: Instrument) {
    writeAddress(
      { instrument, timeframe, leftEdgeTime: null },
      "new step for Back",
    );
  }

  return (
    <main className="relative h-dvh">
      <CenteredMessage>
        We don't have this coin.
        <button
          type="button"
          onClick={() => setIsPickerOpen(true)}
          className="min-h-11 rounded-lg bg-accent px-4 font-bold text-accent-ink hover:bg-accent-hover"
        >
          Choose a coin
        </button>
      </CenteredMessage>
      {isPickerOpen && (
        <InstrumentPicker
          instruments={instruments}
          selected={null}
          onSelect={open}
          onClose={() => setIsPickerOpen(false)}
        />
      )}
    </main>
  );
}
