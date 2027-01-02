import type { Candle, Instrument } from "@/features/chart/types";
import { API_BASE_PATH, apiFetch } from "@/lib/api/browser-fetch";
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

/** What our server says over the page's websocket. */
export type LiveMessage =
  | { type: "coin_list_updated"; instruments: Instrument[] }
  | { type: "price_updated"; instrumentId: number; minutes: Candle[] }
  | { type: "price_feed_stopped"; instrumentId: number }
  | { type: "still_connected" };

/** Websocket messages aren't in the API's schema, only the coins and candles in them are. */
type LiveMessageBody =
  | { type: "coin_list_updated"; instruments: InstrumentResponse[] }
  | { type: "price_updated"; instrument_id: number; candles: CandleResponse[] }
  | { type: "price_feed_stopped"; instrument_id: number }
  | { type: "still_connected" };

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

/** Where the page's websocket connects to. */
export function liveUrl(): string {
  const url = new URL(`${API_BASE_PATH}/chart/live`, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.href;
}

/** Null for a type this page doesn't know: the server can be newer than an open page. */
export function readLiveMessage(text: string): LiveMessage | null {
  const message: LiveMessageBody = JSON.parse(text);
  switch (message.type) {
    case "coin_list_updated":
      return {
        type: message.type,
        instruments: message.instruments.map(instrumentFrom),
      };
    case "price_updated":
      return {
        type: message.type,
        instrumentId: message.instrument_id,
        minutes: message.candles.map(candleFrom),
      };
    case "price_feed_stopped":
      return { type: message.type, instrumentId: message.instrument_id };
    case "still_connected":
      return message;
    default:
      return null;
  }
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
