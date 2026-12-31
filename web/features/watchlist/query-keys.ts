/** Neither may be the start of the other: TanStack Query would refetch both. */
export const watchlistKeys = {
  watchlist: ["watchlist", "coins"] as const,
  availablePairs: ["watchlist", "available-pairs"] as const,
};
