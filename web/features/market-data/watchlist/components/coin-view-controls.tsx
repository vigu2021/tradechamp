"use client";

import { MARKET_NAMES } from "@/features/market-data/instrument-names";
import type { WatchedInstrument } from "@/features/market-data/types";
import {
  type CoinOrder,
  type CoinView,
  coinsInView,
} from "@/features/market-data/watchlist/coin-view";

const GROUP_OPTIONS: Option<CoinView["group"]>[] = [
  { value: "all", label: "All" },
  { value: "problem", label: "Needs a look" },
  { value: "loading", label: "Loading" },
  { value: "up_to_date", label: "Up to date" },
];
const MARKET_OPTIONS: Option<CoinView["market"]>[] = [
  { value: "all", label: "All markets" },
  { value: "spot", label: MARKET_NAMES.spot },
  { value: "perp", label: MARKET_NAMES.perp },
];
const ORDER_OPTIONS: Option<CoinOrder>[] = [
  { value: "status", label: "Sort: status" },
  { value: "name", label: "Sort: name" },
  { value: "history", label: "Sort: longest history" },
];

type Option<Value> = { value: Value; label: string };

type CoinViewControlsProps = {
  coins: WatchedInstrument[];
  view: CoinView;
  onChange: (view: CoinView) => void;
};

export function CoinViewControls({
  coins,
  view,
  onChange,
}: CoinViewControlsProps) {
  return (
    <div className="mb-5 flex flex-col gap-3.5 lg:flex-row lg:items-center lg:justify-between">
      <fieldset className="flex flex-wrap gap-1.5">
        <legend className="sr-only">Filter by status</legend>
        {GROUP_OPTIONS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === view.group}
            onClick={() => onChange({ ...view, group: value })}
            className="min-h-11 rounded-lg border border-line px-3.5 font-medium hover:bg-panel aria-pressed:border-edge aria-pressed:bg-raised"
          >
            {label}{" "}
            <span className="font-normal text-soft">
              {coinsInView(coins, { ...view, group: value }).length}
            </span>
          </button>
        ))}
      </fieldset>
      <div className="flex gap-2">
        <Select
          label="Market"
          options={MARKET_OPTIONS}
          selected={view.market}
          onSelect={(market) => onChange({ ...view, market })}
        />
        <Select
          label="Sort by"
          options={ORDER_OPTIONS}
          selected={view.order}
          onSelect={(order) => onChange({ ...view, order })}
        />
      </div>
    </div>
  );
}

type SelectProps<Value> = {
  label: string;
  options: Option<Value>[];
  selected: Value;
  onSelect: (value: Value) => void;
};

function Select<Value extends string>({
  label,
  options,
  selected,
  onSelect,
}: SelectProps<Value>) {
  return (
    <div className="relative min-w-0 flex-1 lg:flex-none">
      <select
        aria-label={label}
        value={selected}
        onChange={(event) => {
          const option = options[event.target.selectedIndex];
          if (option) {
            onSelect(option.value);
          }
        }}
        className="h-11 w-full appearance-none truncate rounded-lg border border-line bg-panel pr-9 pl-3 hover:bg-raised"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <svg
        width="11"
        height="7"
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-3.5 -translate-y-1/2 fill-none stroke-soft stroke-2"
      >
        <path d="M1 1l4.5 4.5L10 1" />
      </svg>
    </div>
  );
}
