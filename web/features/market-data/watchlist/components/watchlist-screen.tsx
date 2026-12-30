"use client";

import Link from "next/link";
import { useState } from "react";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { LoadingMark } from "@/components/layout/loading-mark";
import {
  formatTradingPair,
  formatTradingPairAndMarket,
  MARKET_NAMES,
} from "@/features/market-data/instrument-names";
import type { WatchedInstrument } from "@/features/market-data/types";
import { AddCoinSheet } from "@/features/market-data/watchlist/components/add-coin-sheet";
import { RemoveCoinDialog } from "@/features/market-data/watchlist/components/remove-coin-dialog";
import { watchlistErrorMessage } from "@/features/market-data/watchlist/error-messages";
import { useWatchlist } from "@/features/market-data/watchlist/hooks";
import {
  historyLabel,
  statusLabel,
} from "@/features/market-data/watchlist/status-label";
import type { WatchStatus } from "@/lib/api/generated";

const STATUS_COLORS: Record<WatchStatus, string> = {
  waiting: "text-soft",
  loading: "text-ink",
  up_to_date: "text-success",
  behind: "text-accent",
  not_trading: "text-accent",
  failed: "text-error",
  not_updating: "text-error",
};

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
    <main className="mx-auto w-full max-w-4xl px-4 py-4 min-[22rem]:px-6 md:px-8">
      <div className="mb-4 flex min-h-11 items-center justify-between gap-3">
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
      <ul>
        {watchlist.data?.map((coin) => (
          <CoinRow
            key={coin.id}
            coin={coin}
            shownAt={watchlist.dataUpdatedAt}
            onRemove={() => setCoinIdToRemove(coin.id)}
          />
        ))}
      </ul>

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

type CoinRowProps = {
  coin: WatchedInstrument;
  shownAt: number;
  onRemove: () => void;
};

function CoinRow({ coin, shownAt, onRemove }: CoinRowProps) {
  return (
    <li className="flex items-center gap-3 border-t border-line py-2.5">
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 md:grid md:grid-cols-[minmax(0,1fr)_9rem_minmax(0,1.4fr)]">
        <p className="w-full wrap-anywhere md:w-auto">
          <CoinName coin={coin} />{" "}
          <span className="text-sm text-soft">{MARKET_NAMES[coin.market]}</span>
        </p>
        <p
          className={`text-sm ${STATUS_COLORS[coin.status]} md:col-start-3 md:row-start-1 md:text-base`}
        >
          {statusLabel(coin, shownAt)}
        </p>
        <p className="text-sm text-soft empty:hidden md:col-start-2 md:row-start-1 md:text-base">
          {historyLabel(coin)}
        </p>
      </div>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${formatTradingPairAndMarket(coin)}`}
        className="min-h-11 flex-none rounded-lg border border-edge px-3 font-medium hover:bg-raised"
      >
        Remove
      </button>
    </li>
  );
}

/** Leads to the chart, which only has the coins that are ready. */
function CoinName({ coin }: { coin: WatchedInstrument }) {
  const name = formatTradingPair(coin);
  if (!coin.isReady) {
    return <span className="font-semibold">{name}</span>;
  }

  const { symbol, market } = coin;
  return (
    <Link
      href={`/chart?${new URLSearchParams({ coin: symbol, market })}`}
      className="font-semibold underline decoration-edge underline-offset-4 hover:decoration-ink"
    >
      {name}
    </Link>
  );
}
