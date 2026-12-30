import { formatTradingPairAndMarket } from "@/features/market-data/instrument-names";
import type { WatchedInstrument } from "@/features/market-data/types";
import type { Market, WatchStatus } from "@/lib/api/generated";

export type CoinGroup = "problem" | "loading" | "up_to_date";
export type CoinOrder = "status" | "name" | "history";

/** Which coins the page shows, and in which order. */
export type CoinView = {
  group: CoinGroup | "all";
  market: Market | "all";
  order: CoinOrder;
};

export const FIRST_VIEW: CoinView = {
  group: "all",
  market: "all",
  order: "status",
};

const GROUPS: Record<WatchStatus, CoinGroup> = {
  not_updating: "problem",
  failed: "problem",
  not_trading: "problem",
  behind: "problem",
  loading: "loading",
  waiting: "loading",
  up_to_date: "up_to_date",
};
const GROUP_RANKS: Record<CoinGroup, number> = {
  problem: 0,
  loading: 1,
  up_to_date: 2,
};

type CompareCoins = (a: WatchedInstrument, b: WatchedInstrument) => number;

const COMPARE_COINS: Record<CoinOrder, CompareCoins> = {
  status: (a, b) =>
    GROUP_RANKS[GROUPS[a.status]] - GROUP_RANKS[GROUPS[b.status]],
  name: (a, b) =>
    formatTradingPairAndMarket(a).localeCompare(formatTradingPairAndMarket(b)),
  history: (a, b) => historyLength(b) - historyLength(a),
};

/** Coins that compare the same stay in the order they were added. */
export function coinsInView(
  coins: WatchedInstrument[],
  { group, market, order }: CoinView,
): WatchedInstrument[] {
  return coins
    .filter(
      (coin) =>
        (group === "all" || GROUPS[coin.status] === group) &&
        (market === "all" || coin.market === market),
    )
    .toSorted(COMPARE_COINS[order]);
}

/** Below 0 without prices, since a coin with one candle has a length of 0. */
function historyLength({ history }: WatchedInstrument): number {
  return history ? history.newestOpenTime - history.oldestOpenTime : -1;
}
