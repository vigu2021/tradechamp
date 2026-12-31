import {
  type QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  addToWatchlist,
  listAvailablePairs,
  listWatchlist,
  removeFromWatchlist,
} from "@/features/market-data/api";
import { marketDataKeys } from "@/features/market-data/query-keys";
import type {
  Instrument,
  WatchedInstrument,
} from "@/features/market-data/types";

const REFRESH_MS = 5000;
const AVAILABLE_PAIRS_FRESH_MS = 5 * 60_000;

/** The watchlist, asked for again every 5 seconds, so a coin's progress moves by itself. */
export function useWatchlist() {
  return useQuery({
    queryKey: marketDataKeys.watchlist,
    queryFn: async ({ client, signal }) => {
      const watchlist = await listWatchlist(signal);
      forgetOutdatedChartCoins(client, watchlist);
      return watchlist;
    },
    // Without a list yet, asking again would swap the error message and its "Try again" for "Loading..." each time.
    refetchInterval: ({ state }) => (state.data ? REFRESH_MS : false),
  });
}

/** Everything Binance trades that can be added. New coins are rare, so it isn't asked for each time the search opens. */
export function useAvailablePairs() {
  return useQuery({
    queryKey: marketDataKeys.availablePairs,
    queryFn: ({ signal }) => listAvailablePairs(signal),
    staleTime: AVAILABLE_PAIRS_FRESH_MS,
  });
}

export function useAddToWatchlist() {
  const refreshWatchlist = useRefreshWatchlist();
  return useMutation({
    mutationFn: addToWatchlist,
    onSettled: refreshWatchlist,
  });
}

export function useRemoveFromWatchlist() {
  const refreshWatchlist = useRefreshWatchlist();
  return useMutation({
    mutationFn: removeFromWatchlist,
    onSettled: refreshWatchlist,
  });
}

function useRefreshWatchlist() {
  const queryClient = useQueryClient();

  return (_nothing: unknown, error: Error | null) => {
    // Not left to the new watchlist, which may never arrive. A chart that is open asks for its coins by itself.
    void queryClient.resetQueries({
      queryKey: marketDataKeys.instruments,
      type: "inactive",
    });
    // Also after an error: the change can be saved while its answer got lost.
    const refreshed = queryClient.invalidateQueries({
      queryKey: marketDataKeys.watchlist,
    });
    // A change that worked counts as pending until the list shows it. A failed one says so at once.
    return error ? undefined : refreshed;
  };
}

/** The chart remembers its own list, and would open with a coin that is gone, or say it doesn't have a new one. */
function forgetOutdatedChartCoins(
  queryClient: QueryClient,
  watchlist: WatchedInstrument[],
): void {
  const chartCoins = queryClient.getQueryData<Instrument[]>(
    marketDataKeys.instruments,
  );
  const chartCoinIds = new Set(chartCoins?.map(({ id }) => id));
  const readyCoins = watchlist.filter(({ isReady }) => isReady);
  const isOutdated =
    chartCoinIds.size !== readyCoins.length ||
    readyCoins.some(({ id }) => !chartCoinIds.has(id));

  if (chartCoins && isOutdated) {
    // Not removed: a chart page that Next.js keeps hidden holds on to this query, and asks again once it shows.
    void queryClient.resetQueries({ queryKey: marketDataKeys.instruments });
  }
}
