"use client";

import { useState } from "react";

import { Sheet } from "@/components/dialogs/sheet";
import {
  formatTradingPair,
  MARKET_NAMES,
} from "@/features/market-data/instrument-names";
import type { Instrument } from "@/features/market-data/types";

type InstrumentPickerProps = {
  instruments: Instrument[];
  selected: Instrument | null;
  onSelect: (instrument: Instrument) => void;
  onClose: () => void;
};

export function InstrumentPicker({
  instruments,
  selected,
  onSelect,
  onClose,
}: InstrumentPickerProps) {
  const [search, setSearch] = useState("");

  const foundInstruments = instruments.filter(({ symbol }) =>
    matches(symbol, search),
  );
  const [firstFound] = foundInstruments;

  function select(instrument: Instrument) {
    onSelect(instrument);
    onClose();
  }

  return (
    <Sheet label="Choose a coin" onClose={onClose} className="md:ml-14">
      <div className="flex max-h-[80dvh] flex-col p-3.5 md:max-h-[min(36rem,80dvh)]">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (firstFound) {
              select(firstFound);
            }
          }}
        >
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            aria-label="Search coins"
            placeholder="Search coins"
            autoComplete="off"
            className="min-h-11 w-full rounded-lg border border-edge bg-page px-3 text-base placeholder:text-soft"
          />
        </form>
        <ul className="mt-2 min-h-50 flex-1 overflow-y-auto">
          {foundInstruments.map((instrument) => (
            <li key={instrument.id}>
              <button
                type="button"
                aria-current={instrument.id === selected?.id}
                onClick={() => select(instrument)}
                className="min-h-11 w-full rounded-lg px-3 text-left font-semibold hover:bg-raised/60 aria-[current=true]:bg-raised"
              >
                {formatTradingPair(instrument)}{" "}
                <span className="text-sm font-normal text-soft">
                  {MARKET_NAMES[instrument.market]}
                </span>
              </button>
            </li>
          ))}
          {!firstFound && (
            <li className="px-3 py-2.5 text-soft">No coins found.</li>
          )}
        </ul>
        <p className="mt-2 border-t border-line pt-2.5 text-xs text-soft">
          TradingView Lightweight Charts™. Copyright (c) 2025 TradingView, Inc.{" "}
          <a
            href="https://www.tradingview.com/"
            target="_blank"
            rel="noreferrer"
            className="underline"
          >
            https://www.tradingview.com/
          </a>
        </p>
      </div>
    </Sheet>
  );
}

/** "btc" and "btc/usdt" both find BTCUSDT. */
function matches(symbol: string, search: string): boolean {
  const searchedSymbol = search.replaceAll(/[\s/]/g, "").toUpperCase();
  return symbol.includes(searchedSymbol);
}
