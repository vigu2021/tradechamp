import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addToWatchlist,
  listAvailablePairs,
  listWatchlist,
  removeFromWatchlist,
} from "@/features/market-data/api";
import { marketDataKeys } from "@/features/market-data/query-keys";

const REFRESH_MS = 5000;
const AVAILABLE_PAIRS_FRESH_MS = 5 * 60_000;

/** The watchlist, asked for again every 5 seconds, so a coin's progress moves by itself. */
export function useWatchlist() {
  return useQuery({
    queryKey: marketDataKeys.watchlist,
    queryFn: ({ signal }) => listWatchlist(signal),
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
    // The chart remembers its own list, which would show a coin that is loading again. Its page isn't open now, and
    // only "all" asks for a list no open page uses.
    void queryClient.invalidateQueries({
      queryKey: marketDataKeys.instruments,
      refetchType: "all",
    });
    // Also after an error: the change can be saved while its answer got lost.
    const refreshed = queryClient.invalidateQueries({
      queryKey: marketDataKeys.watchlist,
    });
    // A change that worked counts as pending until the list shows it. A failed one says so at once.
    return error ? undefined : refreshed;
  };
}
