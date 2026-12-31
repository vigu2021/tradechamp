"use client";

import Link from "next/link";
import { useState } from "react";

import {
  formatTradingPairAndMarket,
  MARKET_NAMES,
} from "@/features/market-data/instrument-names";
import type { WatchedInstrument } from "@/features/market-data/types";
import {
  CoinMenu,
  type CoinMenuPlace,
} from "@/features/market-data/watchlist/components/coin-menu";
import {
  formatMonth,
  statusDetail,
  statusLabel,
} from "@/features/market-data/watchlist/status-label";
import {
  historyStretch,
  type Timeline,
  yearMarks,
} from "@/features/market-data/watchlist/timeline";
import type { WatchStatus } from "@/lib/api/generated";

// On a phone or tablet the bar gets a line of its own, under the rest.
const ROW_COLUMNS =
  "grid grid-cols-[minmax(0,1fr)_auto_2.75rem] items-center gap-x-2 gap-y-1.5 lg:grid-cols-[10rem_minmax(0,1fr)_12rem_2.75rem] lg:gap-x-6";
const BAR_CELL =
  "col-span-full row-start-2 lg:col-span-1 lg:col-start-2 lg:row-start-1";

const STATUS_COLORS: Record<WatchStatus, string> = {
  waiting: "text-soft",
  loading: "text-ink",
  up_to_date: "text-success",
  behind: "text-accent",
  not_trading: "text-error",
  failed: "text-error",
  not_updating: "text-error",
};

/** The years above the bars. Hidden from screen readers: each bar says its own dates. */
export function TimelineHeader({ timeline }: { timeline: Timeline }) {
  return (
    <div aria-hidden="true" className={`${ROW_COLUMNS} text-xs text-soft`}>
      <div className={`${BAR_CELL} relative flex justify-between pb-2`}>
        <span>{formatMonth(timeline.start)}</span>
        {yearMarks(timeline).map(({ year, left }) => (
          <span key={year} className="absolute" style={{ left: `${left}%` }}>
            {year}
          </span>
        ))}
        <span>Now</span>
      </div>
    </div>
  );
}

type OpenMenu = { place: CoinMenuPlace; rowIndex: number };

type CoinRowProps = {
  coin: WatchedInstrument;
  rowIndex: number;
  timeline: Timeline;
  onRemove: () => void;
};

export function CoinRow({ coin, rowIndex, timeline, onRemove }: CoinRowProps) {
  const [openMenu, setOpenMenu] = useState<OpenMenu | null>(null);
  // A refresh can move the row, and the menu would stay behind, next to another coin.
  if (openMenu !== null && openMenu.rowIndex !== rowIndex) {
    setOpenMenu(null);
  }

  const name = formatTradingPairAndMarket(coin);
  // The chart only has the coins that are ready.
  const chartAddress = coin.isReady
    ? `/chart?${new URLSearchParams({ coin: coin.symbol, market: coin.market })}`
    : null;

  return (
    <li
      className={`${ROW_COLUMNS} border-t border-line pt-2.5 pb-4 lg:min-h-18 lg:py-2`}
    >
      <p className="wrap-anywhere">
        {chartAddress ? (
          <Link
            href={chartAddress}
            aria-label={`${name} chart`}
            className="text-lg font-semibold hover:text-accent-hover"
          >
            {coin.baseAsset}
          </Link>
        ) : (
          <span className="text-lg font-semibold">{coin.baseAsset}</span>
        )}{" "}
        <span className="text-sm text-soft">{MARKET_NAMES[coin.market]}</span>
      </p>
      <div className={BAR_CELL}>
        <HistoryBar coin={coin} timeline={timeline} />
      </div>
      <div className="text-right lg:text-left">
        <p className={`font-medium ${STATUS_COLORS[coin.status]}`}>
          {statusLabel(coin)}
        </p>
        <p className="text-sm text-soft empty:hidden">
          {statusDetail(coin, timeline.end)}
        </p>
      </div>
      <button
        type="button"
        aria-label={`Options for ${name}`}
        aria-haspopup="dialog"
        onClick={(event) => {
          const { right, bottom } = event.currentTarget.getBoundingClientRect();
          setOpenMenu({ place: { right, top: bottom }, rowIndex });
        }}
        className="grid size-11 place-items-center rounded-lg text-soft hover:bg-raised"
      >
        <svg
          width="20"
          height="4"
          aria-hidden="true"
          className="fill-current stroke-none"
        >
          <circle cx="2" cy="2" r="2" />
          <circle cx="10" cy="2" r="2" />
          <circle cx="18" cy="2" r="2" />
        </svg>
      </button>
      {openMenu && (
        <CoinMenu
          coin={coin}
          chartAddress={chartAddress}
          place={openMenu.place}
          onRemove={onRemove}
          onClose={() => setOpenMenu(null)}
        />
      )}
    </li>
  );
}

function HistoryBar({
  coin,
  timeline,
}: {
  coin: WatchedInstrument;
  timeline: Timeline;
}) {
  const { history } = coin;
  if (!history) {
    return <div className="h-3.5 rounded border border-raised bg-panel" />;
  }

  const { left, width } = historyStretch(history, timeline);
  const [oldestMonth, newestMonth] = [
    history.oldestOpenTime,
    history.newestOpenTime,
  ].map(formatMonth);
  // A coin that is new on Binance has almost no width, and has to be seen too.
  const barLeft = `min(${left}%, 100% - 0.25rem)`;
  return (
    <div
      role="img"
      aria-label={`Prices from ${oldestMonth} to ${newestMonth}${coin.isTrading ? "" : ", when trading stopped"}`}
      className="relative h-3.5 rounded border border-raised bg-panel"
    >
      <div
        // Its own colours in high contrast too, which would paint it like the page.
        className={`absolute -inset-y-px min-w-1 rounded forced-color-adjust-none ${coin.status === "loading" ? "bg-accent" : "bg-edge"} transition-[left,width] duration-500 motion-reduce:transition-none`}
        style={{ left: barLeft, width: `${width}%` }}
      >
        {!coin.isTrading && (
          <div className="absolute -inset-y-1.5 right-0 w-0.75 rounded-sm bg-error" />
        )}
      </div>
    </div>
  );
}
