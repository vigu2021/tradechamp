import {
  type BinanceCandle,
  heartbeatMessage,
  listBinanceCandles,
  MAX_BINANCE_CANDLES,
  openCandleStream,
  readStreamMessage,
  type StreamMessage,
  TooManyRequestsError,
} from "@/features/chart/binance";
import {
  type LiveCandles,
  type LiveStatus,
  NO_LIVE_CANDLES,
  withNewerVersions,
} from "@/features/chart/engine/live-candles";
import { candleStart, TIMEFRAME_RULES } from "@/features/chart/timeframes";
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

/** What a feed leaves for the next one: without it, every switch of timeframe would start both waits again. */
export type FeedMemory = {
  /** From then on it is lost. Null while it is live, and for another coin. */
  patienceUntil: number | null;
  /** Binance said to ask nothing before this. */
  slowDownUntil: number;
};

/**
 * The live candles of one chart, which keeps itself connected. Another coin or timeframe gets a feed of its own, so
 * nothing of the chart before it can arrive.
 */
export class LiveFeed {
  private live = NO_LIVE_CANDLES;
  private connection: Connection | null = null;
  private failedTries = 0;
  private readonly closing = new AbortController();
  private patienceTimer: ReturnType<typeof setTimeout> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly chart: FeedChart,
    private readonly memory: FeedMemory,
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
    if (this.isToldToWait) {
      this.retryAfter(0);
    } else {
      this.openConnection();
    }
  }

  close(): void {
    this.closing.abort();
    this.connection?.close();
    clearTimeout(this.patienceTimer);
    clearTimeout(this.retryTimer);
  }

  private openConnection(): void {
    this.connection = new Connection(this.chart, {
      onCaughtUp: (candles, coveredFrom, knownUntil) => {
        this.failedTries = 0;
        this.memory.patienceUntil = null;
        this.live = { ...this.live, status: "live" };
        this.addCandles(candles, coveredFrom, knownUntil);
      },
      onCandle: (candle, knownUntil) => {
        const { newestSavedMinute, timeframe } = this.chart;
        const unsavedFrom = candleStart(newestSavedMinute(), timeframe);
        // Candles left out once are gone, also if the chart goes back to what our server had saved earlier.
        const coveredFrom = Math.max(this.live.coveredFrom, unsavedFrom);
        this.addCandles([candle], coveredFrom, knownUntil);
      },
      onOverdue: () => {
        this.memory.patienceUntil = null;
        this.changeStatus("connecting");
        this.startPatienceTimer();
      },
      onAlive: () => {
        this.memory.patienceUntil = null;
        this.changeStatus("live");
      },
      onLost: (error) => this.onLost(error),
    });
  }

  /** Leaves out the ones before `coveredFrom`, or a chart that stays open for days would keep them all. */
  private addCandles(
    newCandles: BinanceCandle[],
    coveredFrom: number,
    knownUntil: number,
  ): void {
    const keptCandles = this.live.candles.filter(
      ({ openTime }) => openTime >= coveredFrom,
    );
    this.change({
      candles: withNewerVersions(keptCandles, newCandles),
      coveredFrom,
      // After connecting again, an answer without a time can say less than we knew already.
      knownUntil: Math.max(this.live.knownUntil, knownUntil),
    });
  }

  private onLost(error?: unknown): void {
    this.connection?.close();
    if (this.live.status === "live") {
      this.memory.patienceUntil = Date.now();
      this.changeStatus("lost");
    }
    if (error instanceof TooManyRequestsError) {
      this.memory.slowDownUntil = Date.now() + SLOW_DOWN_WAIT_MS;
    }

    const usualWaitMs =
      RETRY_WAITS_MS[Math.min(this.failedTries, RETRY_WAITS_MS.length - 1)];
    this.failedTries += 1;
    this.retryAfter(usualWaitMs ?? 0);
  }

  private get isToldToWait(): boolean {
    return Date.now() < this.memory.slowDownUntil;
  }

  /** Later if Binance said so. */
  private retryAfter(waitMs: number): void {
    const slowDownMs = this.memory.slowDownUntil - Date.now();
    clearTimeout(this.retryTimer);
    this.retryTimer = setTimeout(
      () => this.retry(),
      Math.max(waitMs, slowDownMs),
    );
  }

  private retry(): void {
    clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
    this.openConnection();
  }

  private retryNow(): void {
    if (this.retryTimer && !this.isToldToWait) {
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
      this.connection.sendHeartbeat();
    }
  }

  private startPatienceTimer(): void {
    const { memory } = this;
    memory.patienceUntil ??= Date.now() + PATIENCE_MS;
    clearTimeout(this.patienceTimer);
    this.patienceTimer = setTimeout(() => {
      if (this.live.status === "connecting") {
        this.changeStatus("lost");
      }
    }, memory.patienceUntil - Date.now());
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
  /** Every candle from `coveredFrom`, the opening of our newest saved one, up to now. */
  onCaughtUp: (
    candles: BinanceCandle[],
    coveredFrom: number,
    knownUntil: number,
  ) => void;
  onCandle: (candle: BinanceCandle, knownUntil: number) => void;
  /** The device probably slept: nobody knows whether the connection still works until it answers. */
  onOverdue: () => void;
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
  private timer: ReturnType<typeof setTimeout> | undefined;
  private timerEnd = 0;

  constructor(
    private readonly chart: FeedChart,
    private readonly events: ConnectionEvents,
  ) {
    this.socket = openCandleStream(chart.symbol, chart.timeframe);
    this.startTimer(() => events.onLost(), CONNECT_TIMEOUT_MS);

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
    if (this.isOverdue) {
      this.events.onOverdue();
    }
    this.heartbeatId += 1;
    this.socket.send(heartbeatMessage(this.heartbeatId));
    this.startTimer(() => this.events.onLost(), HEARTBEAT_TIMEOUT_MS);
  }

  private async catchUp(): Promise<void> {
    const { symbol, timeframe, newestSavedMinute } = this.chart;
    const { signal } = this.closing;
    const start = candleStart(newestSavedMinute(), timeframe);
    let candles: BinanceCandle[];
    try {
      candles = await listBinanceCandles({ symbol, timeframe, start }, signal);
    } catch (error) {
      if (!signal.aborted) {
        this.events.onLost(error);
      }
      return;
    }
    if (signal.aborted) {
      return;
    }

    const [firstCandle] = candles;
    const newestCandle = candles.at(-1);
    // ponytail: one request. Ask in pages if our server is ever this far behind for long.
    const isAnyMissing =
      firstCandle?.openTime !== start || candles.length >= MAX_BINANCE_CANDLES;
    if (!newestCandle || isAnyMissing || this.isTimerLate) {
      this.events.onLost();
      return;
    }

    const heldCandles = this.heldCandles ?? [];
    this.heldCandles = null;
    this.waitForNextHeartbeat();
    this.events.onCaughtUp(
      [...candles, ...heldCandles],
      start,
      // An answer doesn't say when Binance made it, but never before its newest candle opened.
      Math.max(this.heldUntil, newestCandle.openTime),
    );
  }

  private onMessage(text: string): void {
    let message: StreamMessage;
    try {
      message = readStreamMessage(text);
    } catch (error) {
      this.events.onLost(error);
      return;
    }

    if (message.kind === "heartbeat answer") {
      this.onHeartbeatAnswer(message.id);
      return;
    }

    const { candle, sentAt } = message;
    const { lengthMs } = TIMEFRAME_RULES[this.chart.timeframe];
    // The last message of a candle comes a little after its end, and says nothing of the trades since.
    const knownUntil = Math.min(sentAt, candle.openTime + lengthMs);
    if (this.heldCandles) {
      this.heldCandles.push(candle);
      this.heldUntil = knownUntil;
    } else {
      this.events.onCandle(candle, knownUntil);
    }
  }

  private onHeartbeatAnswer(id: number): void {
    if (id !== this.heartbeatId) {
      return;
    }
    if (this.isTimerLate) {
      this.events.onLost();
      return;
    }

    this.waitForNextHeartbeat();
    this.events.onAlive();
  }

  private waitForNextHeartbeat(): void {
    this.lastAnswerTime = Date.now();
    this.startTimer(() => this.sendHeartbeat(), HEARTBEAT_EVERY_MS);
  }

  private startTimer(act: () => void, waitMs: number): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(act, waitMs);
    this.timerEnd = Date.now() + waitMs;
  }

  /** After a sleep, an answer from before it can arrive ahead of the timer that should have given up on it. */
  private get isTimerLate(): boolean {
    return Date.now() > this.timerEnd;
  }
}
