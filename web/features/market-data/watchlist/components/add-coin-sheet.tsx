"use client";

import { useRef, useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { Sheet } from "@/components/dialogs/sheet";
import {
  formatTradingPair,
  formatTradingPairAndMarket,
  MARKET_NAMES,
  matchesSearch,
  searchPosition,
} from "@/features/market-data/instrument-names";
import type {
  TradingPair,
  WatchedInstrument,
} from "@/features/market-data/types";
import { watchlistErrorMessage } from "@/features/market-data/watchlist/error-messages";
import {
  useAddToWatchlist,
  useAvailablePairs,
} from "@/features/market-data/watchlist/hooks";

const MAX_RESULTS = 50;

type AddCoinSheetProps = {
  watchlist: WatchedInstrument[];
  onClose: () => void;
};

/** Searches everything Binance trades. Stays open, so several coins can be added. */
export function AddCoinSheet({ watchlist, onClose }: AddCoinSheetProps) {
  const [search, setSearch] = useState("");
  const resultsRef = useRef<HTMLDivElement>(null);
  const availablePairs = useAvailablePairs();

  function searchFor(text: string) {
    setSearch(text);
    // The best match is at the top.
    resultsRef.current?.scrollTo({ top: 0 });
  }

  return (
    <Sheet label="Add coin" onClose={onClose} className="md:mx-auto md:w-md">
      <div className="flex h-[80dvh] flex-col p-3.5 md:h-[min(36rem,80dvh)]">
        {/* The field comes first, so the dialog opens with the cursor in it. */}
        <div className="flex flex-none gap-1">
          <input
            type="search"
            value={search}
            onChange={(event) => searchFor(event.target.value)}
            aria-label="Search coins to add"
            placeholder="Search coins to add"
            autoComplete="off"
            className="min-h-11 w-full min-w-0 rounded-lg border border-edge bg-page px-3 text-base placeholder:text-soft"
          />
          <button
            type="button"
            onClick={onClose}
            className="min-h-11 rounded-lg px-3 font-semibold text-accent hover:bg-raised"
          >
            Done
          </button>
        </div>
        <div ref={resultsRef} className="mt-2 flex-1 overflow-y-auto">
          {availablePairs.isPending && (
            <p className="px-1 py-2.5 text-soft">Loading Binance's coins...</p>
          )}
          {availablePairs.isError && !availablePairs.data && (
            <div className="px-1">
              <p role="alert" className="py-2.5 text-error">
                {watchlistErrorMessage(availablePairs.error)}
              </p>
              <TryAgainButton onClick={() => void availablePairs.refetch()} />
            </div>
          )}
          {availablePairs.data && search.trim() !== "" && (
            <FoundPairs
              pairs={findPairs(availablePairs.data, search)}
              watchlist={watchlist}
            />
          )}
        </div>
      </div>
    </Sheet>
  );
}

type FoundPairsProps = { pairs: TradingPair[]; watchlist: TradingPair[] };

function FoundPairs({ pairs, watchlist }: FoundPairsProps) {
  if (pairs.length === 0) {
    return <p className="px-1 py-2.5 text-soft">No coins found.</p>;
  }

  return (
    <ul>
      {pairs.map((pair) => (
        <PairRow
          key={formatTradingPairAndMarket(pair)}
          pair={pair}
          isAdded={watchlist.some(
            ({ symbol, market }) =>
              symbol === pair.symbol && market === pair.market,
          )}
        />
      ))}
    </ul>
  );
}

function PairRow({ pair, isAdded }: { pair: TradingPair; isAdded: boolean }) {
  const add = useAddToWatchlist();

  return (
    <li className="px-1">
      <div className="flex min-h-12 items-center justify-between gap-3">
        <p className="min-w-0 font-semibold wrap-anywhere">
          {formatTradingPair(pair)}{" "}
          <span className="text-sm font-normal text-soft">
            {MARKET_NAMES[pair.market]}
          </span>
        </p>
        <button
          type="button"
          disabled={isAdded || add.isPending}
          onClick={() => add.mutate(pair)}
          aria-label={`${isAdded ? "Added" : "Add"} ${formatTradingPairAndMarket(pair)}`}
          className="min-h-11 flex-none rounded-lg px-3 font-semibold text-accent hover:bg-raised disabled:bg-transparent disabled:text-soft"
        >
          {isAdded ? "Added" : add.isPending ? "Adding..." : "Add"}
        </button>
      </div>
      <p role="alert" className="pb-2 text-sm text-error empty:hidden">
        {add.error && !isAdded && watchlistErrorMessage(add.error)}
      </p>
    </li>
  );
}

/** The best match first: "sol" finds SOLUSDT before SOLVUSDT, and both before RESOLVUSDT. */
function findPairs(pairs: TradingPair[], search: string): TradingPair[] {
  return pairs
    .filter(({ symbol }) => matchesSearch(symbol, search))
    .sort(
      (a, b) =>
        searchPosition(a.symbol, search) - searchPosition(b.symbol, search) ||
        a.symbol.length - b.symbol.length,
    )
    .slice(0, MAX_RESULTS);
}
