import {
  type BinanceCandle,
  heartbeatMessage,
  listBinanceCandles,
  MAX_BINANCE_CANDLES,
  openCandleStream,
  readStreamMessage,
  TooManyRequestsError,
} from "@/features/chart/binance";
import {
  type LiveCandles,
  type LiveStatus,
  NO_LIVE_CANDLES,
  withNewerVersions,
} from "@/features/chart/engine/live-candles";
import { candleStart } from "@/features/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

/** How long it can be connecting before it counts as lost, so a quick switch says nothing. */
const PATIENCE_MS = 3000;
const CONNECT_TIMEOUT_MS = 10_000;
const HEARTBEAT_EVERY_MS = 10_000;
const HEARTBEAT_TIMEOUT_MS = 5000;
const RETRY_WAITS_MS = [1000, 2000, 4000, 8000, 16_000, 30_000];
const SLOW_DOWN_WAIT_MS = 60_000;

type FeedChart = {
  symbol: string;
  timeframe: Timeframe;
  /** The newest minute our server gave us: Binance's candles go on from there. */
  newestSavedMinute: () => number;
};

/**
 * The live candles of one chart, which keeps itself connected. Another coin or timeframe gets a feed of its own, so
 * nothing of the chart before it can arrive.
 */
export class LiveFeed {
  private live = NO_LIVE_CANDLES;
  private connection: Connection | null = null;
  private failedTries = 0;
  private isToldToSlowDown = false;
  private readonly closing = new AbortController();
  private patienceTimer: ReturnType<typeof setTimeout> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly chart: FeedChart,
    private readonly onChange: (live: LiveCandles) => void,
  ) {
    this.startPatienceTimer();
  }

  /** Does nothing the second time. */
  connect(): void {
    if (this.connection || this.retryTimer) {
      return;
    }

    const { signal } = this.closing;
    window.addEventListener("offline", () => this.onOffline(), { signal });
    window.addEventListener("online", () => this.retryNow(), { signal });
    document.addEventListener("visibilitychange", () => this.onVisibility(), {
      signal,
    });
    this.openConnection();
  }

  close(): void {
    this.closing.abort();
    this.connection?.close();
    clearTimeout(this.patienceTimer);
    clearTimeout(this.retryTimer);
  }

  private openConnection(): void {
    this.connection = new Connection(this.chart, {
      onCaughtUp: (newCandles, coveredFrom, knownUntil) => {
        this.failedTries = 0;
        const knownCandles = this.live.candles.filter(
          ({ openTime }) => openTime >= coveredFrom,
        );
        const candles = withNewerVersions(knownCandles, newCandles);
        this.change({ status: "live", candles, coveredFrom, knownUntil });
      },
      onCandle: (candle, knownUntil) => {
        const candles = withNewerVersions(this.live.candles, [candle]);
        this.change({ candles, knownUntil });
      },
      onAlive: () => this.changeStatus("live"),
      onLost: (error) => this.onLost(error),
    });
  }

  private onLost(error?: unknown): void {
    this.connection?.close();
    this.changeStatus("lost");

    this.isToldToSlowDown = error instanceof TooManyRequestsError;
    const usualWait =
      RETRY_WAITS_MS[Math.min(this.failedTries, RETRY_WAITS_MS.length - 1)];
    this.failedTries += 1;
    clearTimeout(this.retryTimer);
    this.retryTimer = setTimeout(
      () => this.retry(),
      this.isToldToSlowDown ? SLOW_DOWN_WAIT_MS : usualWait,
    );
  }

  private retry(): void {
    clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
    this.openConnection();
  }

  private retryNow(): void {
    if (this.retryTimer && !this.isToldToSlowDown) {
      this.retry();
    }
  }

  private onOffline(): void {
    const isWaitingToRetry = this.retryTimer !== undefined;
    if (!isWaitingToRetry) {
      this.onLost();
    }
  }

  private onVisibility(): void {
    if (document.visibilityState !== "visible") {
      return;
    }

    this.retryNow();
    if (this.live.status === "live" && this.connection?.isOverdue) {
      // The device may have slept, and then the connection is gone without a word.
      this.changeStatus("connecting");
      this.startPatienceTimer();
      this.connection.sendHeartbeat();
    }
  }

  private startPatienceTimer(): void {
    clearTimeout(this.patienceTimer);
    this.patienceTimer = setTimeout(() => {
      if (this.live.status === "connecting") {
        this.changeStatus("lost");
      }
    }, PATIENCE_MS);
  }

  private changeStatus(status: LiveStatus): void {
    if (this.live.status !== status) {
      this.change({ status });
    }
  }

  private change(changes: Partial<LiveCandles>): void {
    this.live = { ...this.live, ...changes };
    this.onChange(this.live);
  }
}

type ConnectionEvents = {
  /** Everything from `coveredFrom` up to now is there. */
  onCaughtUp: (
    candles: BinanceCandle[],
    coveredFrom: number,
    knownUntil: number,
  ) => void;
  onCandle: (candle: BinanceCandle, knownUntil: number) => void;
  onAlive: () => void;
  onLost: (error?: unknown) => void;
};

/** One websocket, and the one request for what came before it. Silent once it is closed. */
class Connection {
  private readonly socket: WebSocket;
  private readonly closing = new AbortController();
  /** What arrives before the older candles has to wait, or it would be drawn after a hole. Null once they are there. */
  private heldCandles: BinanceCandle[] | null = [];
  private heldUntil = 0;
  private lastAnswerTime = 0;
  private heartbeatId = 0;
  /** For connecting at first, and then for the next heartbeat or its answer. */
  private timer: ReturnType<typeof setTimeout>;

  constructor(
    private readonly chart: FeedChart,
    private readonly events: ConnectionEvents,
  ) {
    this.socket = openCandleStream(chart.symbol, chart.timeframe);
    this.timer = setTimeout(() => events.onLost(), CONNECT_TIMEOUT_MS);

    const { signal } = this.closing;
    this.socket.addEventListener("open", () => this.catchUp(), { signal });
    this.socket.addEventListener("close", () => events.onLost(), { signal });
    this.socket.addEventListener(
      "message",
      ({ data }) => this.onMessage(data),
      { signal },
    );
  }

  /** Whether an answer should have come by now, if the device was awake. */
  get isOverdue(): boolean {
    return (
      Date.now() - this.lastAnswerTime >
      HEARTBEAT_EVERY_MS + HEARTBEAT_TIMEOUT_MS
    );
  }

  close(): void {
    this.closing.abort();
    clearTimeout(this.timer);
    this.socket.close();
  }

  sendHeartbeat(): void {
    this.heartbeatId += 1;
    this.socket.send(heartbeatMessage(this.heartbeatId));
    this.startTimer(() => this.events.onLost(), HEARTBEAT_TIMEOUT_MS);
  }

  private async catchUp(): Promise<void> {
    const { symbol, timeframe, newestSavedMinute } = this.chart;
    const { signal } = this.closing;
    const start = candleStart(newestSavedMinute(), timeframe);
    try {
      const candles = await listBinanceCandles(
        { symbol, timeframe, start },
        signal,
      );
      if (signal.aborted) {
        return;
      }
      // ponytail: one request. Ask in pages if our server is ever this far behind for long.
      if (candles.length >= MAX_BINANCE_CANDLES) {
        this.events.onLost();
        return;
      }

      const heldCandles = this.heldCandles ?? [];
      this.heldCandles = null;
      const newestOpenTime = candles.at(-1)?.openTime ?? start;
      this.events.onCaughtUp(
        [...candles, ...heldCandles],
        start,
        // An answer doesn't say when Binance made it, but never before its newest candle opened.
        Math.max(this.heldUntil, newestOpenTime),
      );
      this.waitForNextHeartbeat();
    } catch (error) {
      if (!signal.aborted) {
        this.events.onLost(error);
      }
    }
  }

  private onMessage(text: string): void {
    let message: ReturnType<typeof readStreamMessage>;
    try {
      message = readStreamMessage(text);
    } catch (error) {
      this.events.onLost(error);
      return;
    }

    if (message.kind === "heartbeat answer") {
      if (message.id === this.heartbeatId) {
        this.waitForNextHeartbeat();
        this.events.onAlive();
      }
    } else if (this.heldCandles) {
      this.heldCandles.push(message.candle);
      this.heldUntil = message.sentAt;
    } else {
      this.events.onCandle(message.candle, message.sentAt);
    }
  }

  private waitForNextHeartbeat(): void {
    this.lastAnswerTime = Date.now();
    this.startTimer(() => this.sendHeartbeat(), HEARTBEAT_EVERY_MS);
  }

  private startTimer(act: () => void, waitMs: number): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(act, waitMs);
  }
}
