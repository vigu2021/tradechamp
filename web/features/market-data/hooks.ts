import { useQuery } from "@tanstack/react-query";

import { listInstruments } from "@/features/market-data/api";
import { marketDataKeys } from "@/features/market-data/query-keys";

const REFRESH_MS = 5000;

/** The coins, asked for again every 5 seconds: a newer `history` is how the chart knows there are new candles. */
export function useInstruments() {
  return useQuery({
    queryKey: marketDataKeys.instruments,
    queryFn: ({ signal }) => listInstruments(signal),
    // Without a list yet, asking again would swap the error message and its "Try again" for "Loading..." each time.
    refetchInterval: ({ state }) => (state.data ? REFRESH_MS : false),
    // A new object each time, even if nothing changed: that is what lets the chart try again after a failed update.
    structuralSharing: false,
  });
}
