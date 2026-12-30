import type {
  Candle,
  History,
  Instrument,
  TradingPair,
  WatchedInstrument,
} from "@/features/market-data/types";
import { apiFetch, apiSend } from "@/lib/api/browser-fetch";
import type {
  AddToWatchlistRequest,
  CandleResponse,
  InstrumentResponse,
  MarketDataListCandlesParams,
  Timeframe,
  TradingPairResponse,
  WatchedInstrumentResponse,
} from "@/lib/api/generated";

export type CandlesRequest = {
  instrumentId: number;
  timeframe: Timeframe;
  until: number;
  count: number;
};

/** The coins with a chart, in the order they were added. Throws what `apiFetch` throws. */
export async function listInstruments(
  signal: AbortSignal,
): Promise<Instrument[]> {
  const instruments = await apiFetch<InstrumentResponse[]>(
    "/market-data/instruments",
    { signal },
  );
  return instruments.map(instrumentFrom);
}

/** The last `count` candles before `until`, oldest first. Throws what `apiFetch` throws. */
export async function listCandles(
  { instrumentId, timeframe, until, count }: CandlesRequest,
  signal: AbortSignal,
): Promise<Candle[]> {
  const query = new URLSearchParams({
    timeframe,
    until: new Date(until).toISOString(),
    count: String(count),
  } satisfies Record<keyof MarketDataListCandlesParams, string>);
  const candles = await apiFetch<CandleResponse[]>(
    `/market-data/instruments/${instrumentId}/candles?${query}`,
    { signal },
  );
  return candles.map(candleFrom);
}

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

function instrumentFrom(response: InstrumentResponse): Instrument {
  return {
    ...tradingPairFrom(response),
    id: response.id,
    history: historyFrom(response),
    lastPrice: response.last_price,
    price24hAgo: response.price_24h_ago,
  };
}

function tradingPairFrom(response: TradingPairResponse): TradingPair {
  return {
    symbol: response.symbol,
    baseAsset: response.base_asset,
    quoteAsset: response.quote_asset,
    market: response.market,
  };
}

function historyFrom({
  oldest_open_time,
  newest_open_time,
}: Pick<
  InstrumentResponse,
  "oldest_open_time" | "newest_open_time"
>): History | null {
  if (oldest_open_time === null || newest_open_time === null) {
    return null;
  }
  return {
    oldestOpenTime: Date.parse(oldest_open_time),
    newestOpenTime: Date.parse(newest_open_time),
  };
}

function candleFrom(response: CandleResponse): Candle {
  return {
    openTime: Date.parse(response.open_time),
    open: Number(response.open),
    high: Number(response.high),
    low: Number(response.low),
    close: Number(response.close),
    volume: Number(response.volume),
    exact: response,
  };
}
