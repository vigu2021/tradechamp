import { liveUrl, readLiveMessage } from "@/features/chart/api";
import type { Candle, Instrument } from "@/features/chart/types";

/** Our server says something at least every 3 seconds. */
const MAX_SILENCE_MS = 5000;
const LONGEST_RETRY_WAIT_MS = 8000;
const RETRY_WAITS_MS = [1000, 2000, 4000, LONGEST_RETRY_WAIT_MS];

export type PriceChange =
  /** The coin's last 15 minutes, oldest first. */
  | { type: "minutes"; minutes: readonly Candle[] }
  /** Our server gets no prices for this coin. */
  | { type: "stopped" }
  | { type: "lost" };

type LiveSocketEvents = {
  onCoinList: (instruments: Instrument[]) => void;
  /** It couldn't connect. A browser isn't told why, so ask for something else to find out. */
  onRefused: () => void;
};

type Follower = {
  instrumentId: number;
  onChange: (change: PriceChange) => void;
};

/** The page's one websocket to our server. It connects at once, and again whenever it is lost, until `close`. */
export class LiveSocket {
  private socket: WebSocket | null = null;
  /** Our server's first message is the coin list. Until then it can still refuse us. */
  private isConnected = false;
  private follower: Follower | null = null;
  private failedTryCount = 0;
  private silenceEndTime = 0;
  private silenceTimer: ReturnType<typeof setTimeout> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  /** Once aborted, nothing more is heard from the socket it was made for. */
  private connectionController = new AbortController();
  private readonly closeController = new AbortController();

  constructor(private readonly events: LiveSocketEvents) {
    const { signal } = this.closeController;
    window.addEventListener("online", () => this.onBack(), { signal });
    document.addEventListener(
      "visibilitychange",
      () => {
        if (document.visibilityState === "visible") {
          this.onBack();
        }
      },
      { signal },
    );
    this.connect();
  }

  /** One coin at a time. Returns how to stop, which counts at once, also while not connected. */
  followPrice(
    instrumentId: number,
    onChange: (change: PriceChange) => void,
  ): () => void {
    const follower = { instrumentId, onChange };
    this.follower = follower;
    this.sendFollowPrice();
    return () => {
      if (this.follower === follower) {
        this.follower = null;
        this.sendFollowPrice();
      }
    };
  }

  close(): void {
    this.closeController.abort();
    this.disconnect();
    clearTimeout(this.retryTimer);
    this.follower = null;
  }

  private connect(): void {
    clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
    this.connectionController = new AbortController();
    const { signal } = this.connectionController;
    this.socket = new WebSocket(liveUrl());
    this.socket.addEventListener(
      "message",
      ({ data }) => this.onMessage(data),
      { signal },
    );
    this.socket.addEventListener("close", () => this.onLost(), { signal });
    this.startSilenceTimer();
  }

  private disconnect(): void {
    this.connectionController.abort();
    this.socket?.close();
    this.isConnected = false;
    clearTimeout(this.silenceTimer);
  }

  private onMessage(text: string): void {
    // After a sleep, a message from before it can arrive ahead of the timer, with an old price.
    if (this.isSilentTooLong) {
      this.onLost();
      return;
    }

    this.startSilenceTimer();
    const message = readLiveMessage(text);
    switch (message?.type) {
      case "coin_list_updated":
        this.onCoinList(message.instruments);
        break;
      case "price_updated":
        this.tellFollower(message.instrumentId, {
          type: "minutes",
          minutes: message.minutes,
        });
        break;
      case "price_feed_stopped":
        this.tellFollower(message.instrumentId, { type: "stopped" });
        break;
    }
  }

  private onCoinList(instruments: Instrument[]): void {
    const isFirstMessage = !this.isConnected;
    this.isConnected = true;
    this.failedTryCount = 0;
    this.events.onCoinList(instruments);
    if (isFirstMessage && this.follower) {
      this.sendFollowPrice();
    }
  }

  /** A message about the coin before can still be on its way. */
  private tellFollower(instrumentId: number, change: PriceChange): void {
    if (this.follower?.instrumentId === instrumentId) {
      this.follower.onChange(change);
    }
  }

  private onLost(): void {
    const wasConnected = this.isConnected;
    this.disconnect();
    const waitMs = RETRY_WAITS_MS[this.failedTryCount] ?? LONGEST_RETRY_WAIT_MS;
    this.failedTryCount += 1;
    this.retryTimer = setTimeout(() => this.connect(), waitMs);
    if (wasConnected) {
      this.follower?.onChange({ type: "lost" });
    } else {
      this.events.onRefused();
    }
  }

  /** The page is shown again, or the browser is online again. */
  private onBack(): void {
    const isWaitingToRetry = this.retryTimer !== undefined;
    if (isWaitingToRetry) {
      this.connect();
    } else if (this.isSilentTooLong) {
      this.onLost();
      this.connect();
    }
  }

  private sendFollowPrice(): void {
    if (this.isConnected) {
      const instrumentId = this.follower?.instrumentId ?? null;
      this.socket?.send(
        JSON.stringify({ type: "follow_price", instrument_id: instrumentId }),
      );
    }
  }

  private startSilenceTimer(): void {
    clearTimeout(this.silenceTimer);
    this.silenceTimer = setTimeout(() => this.onLost(), MAX_SILENCE_MS);
    this.silenceEndTime = Date.now() + MAX_SILENCE_MS;
  }

  private get isSilentTooLong(): boolean {
    return Date.now() > this.silenceEndTime;
  }
}
