import type { WatchedInstrument } from "@/features/watchlist/types";
import { apiFetch, apiSend } from "@/lib/api/browser-fetch";
import type {
  AddToWatchlistRequest,
  TradingPairResponse,
  WatchedInstrumentResponse,
} from "@/lib/api/generated";
import { historyFrom, type TradingPair, tradingPairFrom } from "@/lib/coins";

/** Every coin we follow and how its updates are going. Only for an admin. Throws what `apiFetch` throws. */
export async function listWatchlist(
  signal: AbortSignal,
): Promise<WatchedInstrument[]> {
  const instruments = await apiFetch<WatchedInstrumentResponse[]>(
    "/market-data/watchlist",
    { signal },
  );
  return instruments.map((response) => ({
    ...tradingPairFrom(response),
    id: response.id,
    isReady: response.is_ready,
    isTrading: response.is_trading,
    history: historyFrom(response),
    status: response.status,
    loadedPercent: response.loaded_percent,
  }));
}

/** Every coin that can be added to the watchlist. Only for an admin. Throws what `apiFetch` throws. */
export async function listAvailablePairs(
  signal: AbortSignal,
): Promise<TradingPair[]> {
  const pairs = await apiFetch<TradingPairResponse[]>(
    "/market-data/watchlist/available",
    { signal },
  );
  return pairs.map(tradingPairFrom);
}

/** Succeeds if the coin is already there. Throws what `apiSend` throws. */
export function addToWatchlist({ symbol, market }: TradingPair): Promise<void> {
  const body: AddToWatchlistRequest = { symbol, market };
  return apiSend("/market-data/watchlist", { method: "POST", body });
}

/** The coin's candles stay. Succeeds if it is already gone. Throws what `apiSend` throws. */
export function removeFromWatchlist(instrumentId: number): Promise<void> {
  return apiSend(`/market-data/watchlist/${instrumentId}`, {
    method: "DELETE",
  });
}
