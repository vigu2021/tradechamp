import { vi } from "vitest";

import type { Candle } from "@/features/chart/types";

type Listener = (event: { data?: string }) => void;

/** Stands in for Binance, so no test reaches the real one. Nothing connects until `isUp` or `open` says so. */
export class FakeBinance {
  isUp = false;
  /** Answers the request for the candles since our newest saved one. */
  answerCandles: () => Promise<Response> = async () => candlesAnswer([]);
  readonly sockets: FakeSocket[] = [];
  readonly requests: { url: URL; signal: AbortSignal }[] = [];

  /** `vi.unstubAllGlobals()` takes it away again. */
  constructor() {
    const binance = this;
    vi.stubGlobal(
      "WebSocket",
      class extends FakeSocket {
        constructor(url: string) {
          super(url);
          binance.sockets.push(this);
          if (binance.isUp) {
            queueMicrotask(() => this.open());
          }
        }
      },
    );
    vi.stubGlobal(
      "fetch",
      (url: string, { signal }: { signal: AbortSignal }) => {
        this.requests.push({ url: new URL(url), signal });
        return this.answerCandles();
      },
    );
  }

  /** The newest one. */
  get socket(): FakeSocket {
    const socket = this.sockets.at(-1);
    if (!socket) {
      throw new Error("Nothing connected to Binance");
    }
    return socket;
  }

  get openSockets(): FakeSocket[] {
    return this.sockets.filter(({ isClosed }) => !isClosed);
  }
}

export class FakeSocket {
  isClosed = false;
  answersHeartbeats = true;
  heartbeatCount = 0;
  private readonly listeners: [string, Listener, AbortSignal?][] = [];

  constructor(readonly url: string) {}

  addEventListener(
    type: string,
    listener: Listener,
    options?: { signal?: AbortSignal },
  ): void {
    this.listeners.push([type, listener, options?.signal]);
  }

  send(text: string): void {
    this.heartbeatCount += 1;
    if (this.answersHeartbeats) {
      const { id } = JSON.parse(text);
      queueMicrotask(() => this.answerHeartbeat(id));
    }
  }

  close(): void {
    this.isClosed = true;
  }

  open(): void {
    this.tell("open");
  }

  drop(): void {
    this.isClosed = true;
    this.tell("close");
  }

  answerHeartbeat(id: number): void {
    this.sendText(JSON.stringify({ result: ["btcusdt@kline_1h"], id }));
  }

  sendCandle(candle: Candle, tradeCount: number, sentAt = Date.now()): void {
    const { open, high, low, close, volume } = candle.exact;
    this.sendText(
      JSON.stringify({
        e: "kline",
        E: sentAt,
        k: {
          t: candle.openTime,
          o: open,
          h: high,
          l: low,
          c: close,
          v: volume,
          n: tradeCount,
        },
      }),
    );
  }

  sendText(data: string): void {
    this.tell("message", { data });
  }

  private tell(type: string, event: { data?: string } = {}): void {
    for (const [listenedType, listener, signal] of [...this.listeners]) {
      if (listenedType === type && !signal?.aborted) {
        listener(event);
      }
    }
  }
}

/** What Binance answers for these candles, each with this many trades. */
export function candlesAnswer(
  candles: readonly Candle[],
  tradeCount = 1,
): Response {
  const rows = candles.map(({ openTime, exact }) => [
    openTime,
    exact.open,
    exact.high,
    exact.low,
    exact.close,
    exact.volume,
    openTime + 1,
    "0",
    tradeCount,
    "0",
    "0",
    "0",
  ]);
  return Response.json(rows);
}
