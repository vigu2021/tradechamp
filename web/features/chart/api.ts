import type { Candle, Instrument } from "@/features/chart/types";
import { apiFetch } from "@/lib/api/browser-fetch";
import type {
  CandleResponse,
  ChartListCandlesParams,
  InstrumentResponse,
  Timeframe,
} from "@/lib/api/generated";
import { historyFrom, tradingPairFrom } from "@/lib/coins";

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
    "/chart/instruments",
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
  } satisfies Record<keyof ChartListCandlesParams, string>);
  const candles = await apiFetch<CandleResponse[]>(
    `/chart/instruments/${instrumentId}/candles?${query}`,
    { signal },
  );
  return candles.map(candleFrom);
}

function instrumentFrom(response: InstrumentResponse): Instrument {
  return {
    ...tradingPairFrom(response),
    id: response.id,
    isTrading: response.is_trading,
    history: historyFrom(response),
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
