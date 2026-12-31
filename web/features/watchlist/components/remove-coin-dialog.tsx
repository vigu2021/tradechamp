"use client";

import { Modal } from "@/components/dialogs/modal";
import { watchlistErrorMessage } from "@/features/watchlist/error-messages";
import { useRemoveFromWatchlist } from "@/features/watchlist/hooks";
import type { WatchedInstrument } from "@/features/watchlist/types";
import { formatTradingPairAndMarket } from "@/lib/coins";

type RemoveCoinDialogProps = { coin: WatchedInstrument; onClose: () => void };

export function RemoveCoinDialog({ coin, onClose }: RemoveCoinDialogProps) {
  const remove = useRemoveFromWatchlist();
  const name = formatTradingPairAndMarket(coin);

  return (
    <Modal
      label={`Remove ${name}?`}
      onClose={onClose}
      className="m-auto w-[min(26rem,calc(100%-2rem))] rounded-xl border border-edge bg-panel shadow-2xl backdrop:bg-black/60"
    >
      <div className="p-5">
        <h2 className="mb-2 text-lg font-semibold">Remove {name}?</h2>
        <p className="text-soft">
          {coin.isTrading
            ? "Its history is kept."
            : `Binance doesn't trade ${name} right now. If you remove it, you can't add it back unless Binance trades it again.`}
        </p>
        <p role="alert" className="mt-3 text-error empty:hidden">
          {remove.error && watchlistErrorMessage(remove.error)}
        </p>
        <div className="mt-5 flex justify-end gap-3">
          <button
            type="button"
            onClick={onClose}
            className="min-h-11 rounded-lg border border-edge px-4 font-medium hover:bg-raised"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={remove.isPending}
            onClick={() => remove.mutate(coin.id, { onSuccess: onClose })}
            className="min-h-11 rounded-lg bg-accent px-4 font-bold text-accent-ink hover:bg-accent-hover disabled:opacity-50"
          >
            {remove.isPending ? "Removing..." : "Remove"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
