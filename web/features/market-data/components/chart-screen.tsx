"use client";

import { useSearchParams } from "next/navigation";
import { useState } from "react";

import {
  type ChartTarget,
  findChart,
  lastChartAddress,
  readAddress,
  writeAddress,
} from "@/features/market-data/chart-address";
import {
  CenteredMessage,
  TryAgainButton,
} from "@/features/market-data/components/centered-message";
import { InstrumentPicker } from "@/features/market-data/components/instrument-picker";
import { OpenChart } from "@/features/market-data/components/open-chart";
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
        checkedAt={instruments.dataUpdatedAt}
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
  /** When we last heard from the API. */
  checkedAt: number;
  isListFailing: boolean;
};

function FoundCoins({
  instruments,
  checkedAt,
  isListFailing,
}: FoundCoinsProps) {
  const searchParams = useSearchParams();
  const [openInstrument, setOpenInstrument] = useState<Instrument | null>(null);

  const target = findChart(
    readAddress(searchParams),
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
        instruments={instruments}
        checkedAt={checkedAt}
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
