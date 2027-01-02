"use client";

import { useEffect, useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import {
  findChart,
  findTimeframe,
  loadLastAddress,
  readAddress,
  writeAddress,
} from "@/features/chart/chart-address";
import { CenteredMessage } from "@/features/chart/components/centered-message";
import { ChartLoading } from "@/features/chart/components/chart-loading";
import { InstrumentPicker } from "@/features/chart/components/dialogs/instrument-picker";
import { MainChart } from "@/features/chart/components/main-chart";
import { useAddressText, useInstruments } from "@/features/chart/hooks";
import { LiveSocketProvider } from "@/features/chart/live-socket-context";
import type { Instrument } from "@/features/chart/types";
import { generalErrorMessage } from "@/lib/api/error-messages";
import type { Timeframe } from "@/lib/api/generated";

/** The whole chart page. The address says which coin and timeframe it shows, so reload, Back and a sent link keep those. */
export function ChartScreen() {
  const instruments = useInstruments();
  const addressText = useAddressText();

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

  const currentAddress = readAddress(new URLSearchParams(addressText));
  const lastAddress = loadLastAddress();
  const target = findChart(currentAddress, instruments.data, lastAddress);
  return (
    <LiveSocketProvider>
      {target ? (
        <MainChart
          target={target}
          instruments={instruments.data}
          isListFailing={instruments.isError}
        />
      ) : (
        <NoChart
          instruments={instruments.data}
          timeframe={findTimeframe(currentAddress, lastAddress)}
        />
      )}
    </LiveSocketProvider>
  );
}

type NoChartProps = { instruments: Instrument[]; timeframe: Timeframe };

/** For a coin we don't have, or while there are none at all. */
function NoChart({ instruments, timeframe }: NoChartProps) {
  const [isPickerOpen, setIsPickerOpen] = useState(true);

  // It can still have the price of the chart that was here, if its coin was removed.
  useEffect(() => {
    document.title = "Chart | Tradechamp";
  }, []);

  function open(instrument: Instrument) {
    writeAddress({ instrument, timeframe }, "push");
  }

  if (instruments.length === 0) {
    return (
      <main className="relative h-dvh">
        <CenteredMessage>No coins yet.</CenteredMessage>
      </main>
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
