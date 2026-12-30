import type { Candle, Instrument } from "@/features/market-data/types";
import { apiFetch } from "@/lib/api/browser-fetch";
import type {
  CandleResponse,
  InstrumentResponse,
  MarketDataListCandlesParams,
  Timeframe,
} from "@/lib/api/generated";

export type CandlesRequest = {
  instrumentId: number;
  timeframe: Timeframe;
  until: number;
  count: number;
};

/** The coins we follow, in the order they were added. Throws what `apiFetch` throws. */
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
  const params: MarketDataListCandlesParams = {
    timeframe,
    until: new Date(until).toISOString(),
    count,
  };
  const query = new URLSearchParams({ ...params, count: String(count) });
  const candles = await apiFetch<CandleResponse[]>(
    `/market-data/instruments/${instrumentId}/candles?${query}`,
    { signal },
  );
  return candles.map(candleFrom);
}

function instrumentFrom(response: InstrumentResponse): Instrument {
  const { id, symbol, market, oldest_open_time, newest_open_time } = response;
  const hasCandles = oldest_open_time !== null && newest_open_time !== null;
  return {
    id,
    symbol,
    baseAsset: response.base_asset,
    quoteAsset: response.quote_asset,
    market,
    history: hasCandles
      ? {
          oldestOpenTime: Date.parse(oldest_open_time),
          newestOpenTime: Date.parse(newest_open_time),
        }
      : null,
    lastPrice: response.last_price,
    price24hAgo: response.price_24h_ago,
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
