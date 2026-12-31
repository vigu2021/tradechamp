"use client";

import Link from "next/link";
import { useEffect } from "react";

import { Modal } from "@/components/dialogs/modal";
import { formatTradingPairAndMarket } from "@/features/market-data/instrument-names";
import type { WatchedInstrument } from "@/features/market-data/types";

/** In pixels: where its top right corner goes. */
export type CoinMenuPlace = { right: number; top: number };

type CoinMenuProps = {
  coin: WatchedInstrument;
  chartAddress: string | null;
  place: CoinMenuPlace;
  onRemove: () => void;
  onClose: () => void;
};

export function CoinMenu({
  coin,
  chartAddress,
  place,
  onRemove,
  onClose,
}: CoinMenuProps) {
  // It would stay behind while its coin moves away.
  useEffect(() => {
    window.addEventListener("scroll", onClose);
    window.addEventListener("resize", onClose);
    return () => {
      window.removeEventListener("scroll", onClose);
      window.removeEventListener("resize", onClose);
    };
  }, [onClose]);

  return (
    <Modal
      label={`Options for ${formatTradingPairAndMarket(coin)}`}
      onClose={onClose}
      className="m-0 w-44 rounded-xl border border-edge bg-panel p-0 shadow-2xl backdrop:bg-transparent"
      // Near the bottom edge it moves up, so all of it stays on screen.
      style={{
        left: `calc(${place.right}px - 11rem)`,
        top: `min(${place.top}px, 100dvh - 7rem)`,
      }}
    >
      <div className="p-1.5">
        {chartAddress && (
          <Link
            href={chartAddress}
            onClick={onClose}
            className="flex min-h-11 items-center rounded-lg px-3 hover:bg-raised"
          >
            Open chart
          </Link>
        )}
        <button
          type="button"
          onClick={() => {
            onClose();
            onRemove();
          }}
          className="flex min-h-11 w-full items-center rounded-lg px-3 text-error hover:bg-raised"
        >
          Remove
        </button>
      </div>
    </Modal>
  );
}
