import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { listInstruments } from "@/features/chart/api";
import { useInstruments } from "@/features/chart/hooks";
import {
  addToWatchlist,
  listAvailablePairs,
  listWatchlist,
  removeFromWatchlist,
} from "@/features/watchlist/api";
import {
  useAddToWatchlist,
  useAvailablePairs,
  useRemoveFromWatchlist,
  useWatchlist,
} from "@/features/watchlist/hooks";
import type { WatchedInstrument } from "@/features/watchlist/types";
import { CHART_COINS_KEY } from "@/lib/coins";
import { makeQueryClient } from "@/lib/query-client";
import { watchedInstrument } from "@/tests/features/watchlist/builders";
import { instrument } from "@/tests/support/coins";

vi.mock("@/features/chart/api");
vi.mock("@/features/watchlist/api");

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
  const { wrapper, chartCoins } = await visitChart();

  vi.mocked(listWatchlist).mockResolvedValue(watchlist);
  const { result } = renderHook(useWatchlist, { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));

  expect(chartCoins() !== undefined).toBe(areKept);
});

it.each([
  {
    change: "adding",
    useChange: () => {
      const add = useAddToWatchlist();
      return () => add.mutate(btc);
    },
  },
  {
    change: "removing",
    useChange: () => {
      const remove = useRemoveFromWatchlist();
      return () => remove.mutate(btc.id);
    },
  },
])("the chart's coins are forgotten after $change, even if it said it failed and no watchlist arrives", async ({
  useChange,
}) => {
  const { wrapper, chartCoins } = await visitChart();
  vi.mocked(addToWatchlist).mockRejectedValue(new Error("answer lost"));
  vi.mocked(removeFromWatchlist).mockRejectedValue(new Error("answer lost"));

  const { result } = renderHook(useChange, { wrapper });
  act(() => result.current());

  await waitFor(() => expect(chartCoins()).toBeUndefined());
});

it("adding a coin asks for the watchlist again, but not for Binance's whole list", async () => {
  const queryClient = makeQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  vi.mocked(listWatchlist).mockResolvedValue([]);
  vi.mocked(listAvailablePairs).mockResolvedValue([]);
  vi.mocked(addToWatchlist).mockResolvedValue();
  const { result } = renderHook(
    () => ({
      watchlist: useWatchlist(),
      availablePairs: useAvailablePairs(),
      add: useAddToWatchlist(),
    }),
    { wrapper },
  );
  await waitFor(() => {
    expect(result.current.watchlist.isSuccess).toBe(true);
    expect(result.current.availablePairs.isSuccess).toBe(true);
  });

  await act(() => result.current.add.mutateAsync(btc));

  expect(listWatchlist).toHaveBeenCalledTimes(2);
  expect(listAvailablePairs).toHaveBeenCalledTimes(1);
});

/** Leaves the chart again, so its coins are only remembered. */
async function visitChart() {
  const queryClient = makeQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const chartCoins = () => queryClient.getQueryData(CHART_COINS_KEY);
  vi.mocked(listInstruments).mockResolvedValue([instrument()]);
  const chart = renderHook(useInstruments, { wrapper });
  await waitFor(() => expect(chartCoins()).toHaveLength(1));
  chart.unmount();

  return { wrapper, chartCoins };
}
