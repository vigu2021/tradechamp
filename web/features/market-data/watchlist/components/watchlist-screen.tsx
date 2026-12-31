"use client";

import { useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { LoadingMark } from "@/components/layout/loading-mark";
import type { WatchedInstrument } from "@/features/market-data/types";
import {
  coinsInView,
  FIRST_VIEW,
} from "@/features/market-data/watchlist/coin-view";
import { AddCoinSheet } from "@/features/market-data/watchlist/components/add-coin-sheet";
import {
  CoinRow,
  TimelineHeader,
} from "@/features/market-data/watchlist/components/coin-row";
import { CoinViewControls } from "@/features/market-data/watchlist/components/coin-view-controls";
import { RemoveCoinDialog } from "@/features/market-data/watchlist/components/remove-coin-dialog";
import { watchlistErrorMessage } from "@/features/market-data/watchlist/error-messages";
import { useWatchlist } from "@/features/market-data/watchlist/hooks";
import { coinTimeline } from "@/features/market-data/watchlist/timeline";

/** The coins Tradechamp follows, for an admin to add to and remove from. */
export function WatchlistScreen() {
  const watchlist = useWatchlist();
  const [isAdding, setIsAdding] = useState(false);
  const [coinIdToRemove, setCoinIdToRemove] = useState<number | null>(null);

  // From the newest list, so the question changes with the coin.
  const coinToRemove = watchlist.data?.find(({ id }) => id === coinIdToRemove);
  if (coinIdToRemove !== null && !coinToRemove) {
    // Already gone. Forgotten too, or the question would come back if the coin did.
    setCoinIdToRemove(null);
  }

  return (
    <main className="mx-auto w-full max-w-6xl px-4 py-4 min-[22rem]:px-6 md:px-8">
      <div className="mb-6 flex min-h-11 items-center justify-between gap-3">
        <h1 className="text-3xl font-[520] tracking-tight">Watchlist</h1>
        {watchlist.data && (
          <button
            type="button"
            onClick={() => setIsAdding(true)}
            className="min-h-11 rounded-lg bg-accent px-4 font-bold text-accent-ink hover:bg-accent-hover"
          >
            Add coin
          </button>
        )}
      </div>

      {watchlist.isPending && (
        <div className="grid min-h-60 place-items-center">
          <LoadingMark />
        </div>
      )}
      {watchlist.isError && (
        <div className="flex flex-wrap items-center gap-x-2">
          <p role="alert" className="py-2.5 text-error">
            {watchlist.data
              ? "Couldn't refresh the list."
              : watchlistErrorMessage(watchlist.error)}
          </p>
          <TryAgainButton onClick={() => void watchlist.refetch()} />
        </div>
      )}
      {watchlist.data?.length === 0 && (
        <p className="py-2.5 text-soft">No coins yet.</p>
      )}
      {watchlist.data && watchlist.data.length > 0 && (
        <CoinList
          coins={watchlist.data}
          shownAt={watchlist.dataUpdatedAt}
          onRemove={setCoinIdToRemove}
        />
      )}

      {isAdding && (
        <AddCoinSheet
          watchlist={watchlist.data ?? []}
          onClose={() => setIsAdding(false)}
        />
      )}
      {coinToRemove && (
        <RemoveCoinDialog
          coin={coinToRemove}
          onClose={() => setCoinIdToRemove(null)}
        />
      )}
    </main>
  );
}

type CoinListProps = {
  coins: WatchedInstrument[];
  shownAt: number;
  onRemove: (coinId: number) => void;
};

function CoinList({ coins, shownAt, onRemove }: CoinListProps) {
  const [view, setView] = useState(FIRST_VIEW);
  const shownCoins = coinsInView(coins, view);
  // Of all coins, so the bars stay the same whatever the filter.
  const timeline = coinTimeline(coins, shownAt);
  const isWorkerDown = coins.some(({ status }) => status === "not_updating");

  return (
    <>
      {isWorkerDown && (
        <p role="alert" className="mb-4 text-error">
          No coin is updating: the worker isn't responding.
        </p>
      )}
      <CoinViewControls coins={coins} view={view} onChange={setView} />
      {shownCoins.length === 0 ? (
        <div className="flex flex-wrap items-center gap-x-2 border-t border-line py-4">
          <p className="text-soft">No coins match this filter.</p>
          <button
            type="button"
            onClick={() => setView({ ...FIRST_VIEW, order: view.order })}
            className="min-h-11 rounded-lg px-3 font-semibold text-accent hover:bg-raised"
          >
            Show all coins
          </button>
        </div>
      ) : (
        <>
          <TimelineHeader timeline={timeline} />
          <ul className="border-b border-line">
            {shownCoins.map((coin, rowIndex) => (
              <CoinRow
                key={coin.id}
                coin={coin}
                rowIndex={rowIndex}
                timeline={timeline}
                onRemove={() => onRemove(coin.id)}
              />
            ))}
          </ul>
        </>
      )}
    </>
  );
}
