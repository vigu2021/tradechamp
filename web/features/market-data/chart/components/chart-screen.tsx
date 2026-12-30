"use client";

import { useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import {
  type ChartTarget,
  findChart,
  lastChartAddress,
  readAddress,
  writeAddress,
} from "@/features/market-data/chart/chart-address";
import { CenteredMessage } from "@/features/market-data/chart/components/centered-message";
import { InstrumentPicker } from "@/features/market-data/chart/components/instrument-picker";
import { OpenChart } from "@/features/market-data/chart/components/open-chart";
import { useChartSearch } from "@/features/market-data/chart/hooks";
import { useInstruments } from "@/features/market-data/hooks";
import type { Instrument } from "@/features/market-data/types";
import { generalErrorMessage } from "@/lib/api/error-messages";

/** The whole chart page. The address says what it shows, so reload, Back and a sent link all work. */
export function ChartScreen() {
  const instruments = useInstruments();

  if (instruments.data) {
    return (
      <FoundCoins
        instruments={instruments.data}
        isListFailing={instruments.isError}
      />
    );
  }
  return (
    <main className="relative h-dvh">
      <CenteredMessage>
        {instruments.isError ? (
          <>
            <span role="alert">{generalErrorMessage(instruments.error)}</span>
            <TryAgainButton onClick={() => void instruments.refetch()} />
          </>
        ) : (
          "Loading..."
        )}
      </CenteredMessage>
    </main>
  );
}

type FoundCoinsProps = {
  instruments: Instrument[];
  isListFailing: boolean;
};

function FoundCoins({ instruments, isListFailing }: FoundCoinsProps) {
  const search = useChartSearch();
  const [openInstrument, setOpenInstrument] = useState<Instrument | null>(null);

  const target = findChart(
    readAddress(new URLSearchParams(search)),
    instruments,
    lastChartAddress(),
    openInstrument,
  );
  if (target && target.instrument !== openInstrument) {
    setOpenInstrument(target.instrument);
  }

  if (target) {
    return (
      <OpenChart
        target={target}
        search={search}
        instruments={instruments}
        isListFailing={isListFailing}
        isRemoved={!instruments.includes(target.instrument)}
      />
    );
  }
  return instruments.length === 0 ? (
    <main className="relative h-dvh">
      <CenteredMessage>No coins yet.</CenteredMessage>
    </main>
  ) : (
    <UnknownCoin instruments={instruments} />
  );
}

function UnknownCoin({ instruments }: { instruments: Instrument[] }) {
  const [isPickerOpen, setIsPickerOpen] = useState(true);

  function open(instrument: Instrument) {
    const target: ChartTarget = {
      instrument,
      timeframe: "1h",
      leftEdgeTime: null,
    };
    writeAddress(target, "new step for Back");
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
