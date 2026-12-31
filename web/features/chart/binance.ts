/** Binance's public futures prices, straight from Binance. No other file knows its addresses and formats. */
import { z } from "zod";

import type { Candle } from "@/features/chart/types";
import type { Timeframe } from "@/lib/api/generated";

/** The shorter address without `/market` also connects, and then never sends anything. */
const STREAM_URL = "wss://fstream.binance.com/market/ws";
const CANDLES_URL = "https://fapi.binance.com/fapi/v1/klines";
const SLOW_DOWN_STATUSES = [418, 429];
export const MAX_BINANCE_CANDLES = 1000;

/** Of two versions of the same candle, the one with more trades is newer. */
export type BinanceCandle = Candle & { tradeCount: number };

export type StreamMessage =
  | { kind: "candle"; candle: BinanceCandle; sentAt: number }
  | { kind: "heartbeat answer"; id: number };

export class TooManyRequestsError extends Error {}

const DecimalText = z
  .string()
  .regex(/^\d+(\.\d+)?$/)
  .transform(withoutExtraZeros);

const CandleMessage = z.object({
  E: z.number(),
  k: z.object({
    t: z.number(),
    o: DecimalText,
    h: DecimalText,
    l: DecimalText,
    c: DecimalText,
    v: DecimalText,
    n: z.number(),
  }),
});

const HeartbeatAnswer = z.object({
  id: z.number(),
  result: z.array(z.string()),
});

/** Binance sends each candle as a list, so the order matters. */
const CandleRows = z.array(
  z
    .tuple([
      z.number(),
      DecimalText,
      DecimalText,
      DecimalText,
      DecimalText,
      DecimalText,
      z.number(),
      z.string(),
      z.number(),
    ])
    .rest(z.unknown()),
);

/** Sends the newest candle on every change, and never says so if Binance doesn't have the symbol. */
export function openCandleStream(
  symbol: string,
  timeframe: Timeframe,
): WebSocket {
  return new WebSocket(
    `${STREAM_URL}/${symbol.toLowerCase()}@kline_${timeframe}`,
  );
}

/** A question Binance answers within a second, also for a coin nobody trades. */
export function heartbeatMessage(id: number): string {
  return JSON.stringify({ method: "LIST_SUBSCRIPTIONS", id });
}

/** Throws for a message in another format. */
export function readStreamMessage(text: string): StreamMessage {
  const message = z
    .union([CandleMessage, HeartbeatAnswer])
    .parse(JSON.parse(text));
  if ("id" in message) {
    return { kind: "heartbeat answer", id: message.id };
  }

  const {
    t: openTime,
    o: open,
    h: high,
    l: low,
    c: close,
    v: volume,
    n: tradeCount,
  } = message.k;
  return {
    kind: "candle",
    candle: binanceCandleFrom(
      openTime,
      [open, high, low, close, volume],
      tradeCount,
    ),
    sentAt: message.E,
  };
}

/**
 * The candles from the one opening at `start` up to now, oldest first, and at most `MAX_BINANCE_CANDLES`: then the
 * newest are missing. Throws `TooManyRequestsError` if Binance says to slow down, and another error for any other failure.
 */
export async function listBinanceCandles(
  {
    symbol,
    timeframe,
    start,
  }: { symbol: string; timeframe: Timeframe; start: number },
  signal: AbortSignal,
): Promise<BinanceCandle[]> {
  const query = new URLSearchParams({
    symbol,
    interval: timeframe,
    startTime: String(start),
    limit: String(MAX_BINANCE_CANDLES),
  });
  const response = await fetch(`${CANDLES_URL}?${query}`, { signal });
  if (SLOW_DOWN_STATUSES.includes(response.status)) {
    throw new TooManyRequestsError();
  }
  if (!response.ok) {
    throw new Error(`Binance answered ${response.status}`);
  }

  const rows = CandleRows.parse(await response.json());
  return rows.map(
    ([
      openTime,
      open,
      high,
      low,
      close,
      volume,
      _closeTime,
      _quoteVolume,
      tradeCount,
    ]) =>
      binanceCandleFrom(openTime, [open, high, low, close, volume], tradeCount),
  );
}

function binanceCandleFrom(
  openTime: number,
  [open, high, low, close, volume]: [string, string, string, string, string],
  tradeCount: number,
): BinanceCandle {
  const open_time = new Date(openTime).toISOString();
  return {
    openTime,
    open: Number(open),
    high: Number(high),
    low: Number(low),
    close: Number(close),
    volume: Number(volume),
    exact: { open_time, open, high, low, close, volume },
    tradeCount,
  };
}

/** Like our API writes them: "49121.20" becomes "49121.2", and "100" stays. */
function withoutExtraZeros(text: string): string {
  return text.includes(".") ? text.replace(/\.?0+$/, "") : text;
}
