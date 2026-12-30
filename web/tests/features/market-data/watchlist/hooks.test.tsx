import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { listInstruments } from "@/features/market-data/api";
import { useInstruments } from "@/features/market-data/hooks";
import { marketDataKeys } from "@/features/market-data/query-keys";
import {
  useAddToWatchlist,
  useRemoveFromWatchlist,
} from "@/features/market-data/watchlist/hooks";
import { makeQueryClient } from "@/lib/query-client";
import { instrument } from "@/tests/features/market-data/builders";

vi.mock("@/features/market-data/api");

afterEach(() => {
  vi.resetAllMocks();
});

it.each([
  {
    change: "adding",
    useChange: () => {
      const add = useAddToWatchlist();
      return () => add.mutate(instrument());
    },
  },
  {
    change: "removing",
    useChange: () => {
      const remove = useRemoveFromWatchlist();
      return () => remove.mutate(instrument().id);
    },
  },
])("$change a coin renews the chart's list, though no chart is open", async ({
  useChange,
}) => {
  const queryClient = makeQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const chartCoins = () => queryClient.getQueryData(marketDataKeys.instruments);
  vi.mocked(listInstruments).mockResolvedValue([instrument()]);
  const chart = renderHook(useInstruments, { wrapper });
  await waitFor(() => expect(chartCoins()).toHaveLength(1));
  chart.unmount();

  vi.mocked(listInstruments).mockResolvedValue([]);
  const { result } = renderHook(useChange, { wrapper });
  act(() => result.current());

  await waitFor(() => expect(chartCoins()).toEqual([]));
});
