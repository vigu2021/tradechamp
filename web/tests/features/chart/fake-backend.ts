import { vi } from "vitest";

import type { Candle, Instrument } from "@/features/chart/types";
import type { InstrumentResponse } from "@/lib/api/generated";

type Listener = (event: { data?: string }) => void;

const STILL_CONNECTED_EVERY_MS = 3000;

/** Stands in for our own server's websocket. Nobody gets a price until `minutes` or `sendMinutes` says so. */
export class FakeBackend {
  /** While down, a new connection hangs. */
  isUp = true;
  /** Sent at once after connecting. */
  coins: readonly Instrument[] = [];
  /** The answer to following a coin. */
  minutes: readonly Candle[] = [];
  readonly sockets: FakeSocket[] = [];
  /** Every coin the chart asked for, in order, and null for none. */
  readonly followed: (number | null)[] = [];

  /** `vi.unstubAllGlobals()` takes it away again. */
  constructor() {
    const backend = this;
    vi.stubGlobal(
      "WebSocket",
      class extends FakeSocket {
        constructor(url: string) {
          super(url, (instrumentId) => backend.onFollow(instrumentId));
          backend.sockets.push(this);
          if (backend.isUp) {
            queueMicrotask(() => this.connect(backend.coins));
          }
        }
      },
    );
  }

  /** The newest one. */
  get socket(): FakeSocket {
    const socket = this.sockets.at(-1);
    if (!socket) {
      throw new Error("Nothing connected to the backend");
    }
    return socket;
  }

  get openSockets(): FakeSocket[] {
    return this.sockets.filter(({ isClosed }) => !isClosed);
  }

  private onFollow(instrumentId: number | null): void {
    this.followed.push(instrumentId);
    if (instrumentId !== null && this.minutes.length > 0) {
      const { minutes, socket } = this;
      queueMicrotask(() => socket.sendMinutes(instrumentId, minutes));
    }
  }
}

export class FakeSocket {
  isClosed = false;
  /** As when the network is gone: nobody says that the connection is. */
  isSilent = false;
  private readonly listeners: [string, Listener, AbortSignal?][] = [];

  constructor(
    readonly url: string,
    private readonly onFollow: (instrumentId: number | null) => void,
  ) {}

  addEventListener(
    type: string,
    listener: Listener,
    options?: { signal?: AbortSignal },
  ): void {
    this.listeners.push([type, listener, options?.signal]);
  }

  send(text: string): void {
    const { type, instrument_id } = JSON.parse(text);
    if (type !== "follow_price") {
      throw new Error(`The backend would close the connection: ${text}`);
    }
    this.onFollow(instrument_id);
  }

  close(): void {
    this.isClosed = true;
  }

  connect(coins: readonly Instrument[]): void {
    this.sendCoins(coins);
    this.planStillConnected();
  }

  /** The server ends it, or refuses it. */
  drop(): void {
    this.isClosed = true;
    this.tell("close");
  }

  sendCoins(coins: readonly Instrument[]): void {
    const instruments = coins.map(instrumentResponse);
    this.sendMessage({ type: "coin_list_updated", instruments });
  }

  sendMinutes(instrumentId: number, minutes: readonly Candle[]): void {
    this.sendMessage({
      type: "price_updated",
      instrument_id: instrumentId,
      candles: minutes.map(({ exact }) => exact),
    });
  }

  sendStopped(instrumentId: number): void {
    this.sendMessage({
      type: "price_feed_stopped",
      instrument_id: instrumentId,
    });
  }

  private sendMessage(message: object): void {
    this.tell("message", { data: JSON.stringify(message) });
  }

  private planStillConnected(): void {
    setTimeout(() => {
      if (!this.isClosed && !this.isSilent) {
        this.sendMessage({ type: "still_connected" });
        this.planStillConnected();
      }
    }, STILL_CONNECTED_EVERY_MS);
  }

  private tell(type: string, event: { data?: string } = {}): void {
    for (const [listenedType, listener, signal] of [...this.listeners]) {
      if (listenedType === type && !signal?.aborted) {
        listener(event);
      }
    }
  }
}

function instrumentResponse(instrument: Instrument): InstrumentResponse {
  const { history } = instrument;
  return {
    id: instrument.id,
    symbol: instrument.symbol,
    base_asset: instrument.baseAsset,
    quote_asset: instrument.quoteAsset,
    market: instrument.market,
    is_trading: instrument.isTrading,
    oldest_open_time: history && timeText(history.oldestOpenTime),
    newest_open_time: history && timeText(history.newestOpenTime),
    last_price: instrument.lastPrice,
    price_24h_ago: instrument.price24hAgo,
  };
}

function timeText(time: number): string {
  return new Date(time).toISOString();
}
