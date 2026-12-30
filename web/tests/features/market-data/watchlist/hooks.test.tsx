import { QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { listInstruments, listWatchlist } from "@/features/market-data/api";
import { useInstruments } from "@/features/market-data/hooks";
import { marketDataKeys } from "@/features/market-data/query-keys";
import type { WatchedInstrument } from "@/features/market-data/types";
import { useWatchlist } from "@/features/market-data/watchlist/hooks";
import { makeQueryClient } from "@/lib/query-client";
import {
  instrument,
  watchedInstrument,
} from "@/tests/features/market-data/builders";

vi.mock("@/features/market-data/api");

afterEach(() => {
  vi.resetAllMocks();
});

const btc = watchedInstrument();
const newCoin = watchedInstrument({ id: 2 });

it.each<[string, WatchedInstrument[], boolean]>([
  ["forgets them once a coin is removed", [], false],
  ["forgets them once a new coin is ready", [btc, newCoin], false],
  ["forgets them once another coin took its place", [newCoin], false],
  [
    "keeps them while a new coin loads",
    [btc, { ...newCoin, isReady: false }],
    true,
  ],
])("the chart's coins: %s", async (_case, watchlist, areKept) => {
  const queryClient = makeQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const chartCoins = () => queryClient.getQueryData(marketDataKeys.instruments);
  vi.mocked(listInstruments).mockResolvedValue([instrument()]);
  const chart = renderHook(useInstruments, { wrapper });
  await waitFor(() => expect(chartCoins()).toHaveLength(1));
  chart.unmount();

  vi.mocked(listWatchlist).mockResolvedValue(watchlist);
  const { result } = renderHook(useWatchlist, { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));

  expect(chartCoins() !== undefined).toBe(areKept);
});
