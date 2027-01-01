import {
  type BinanceCandle,
  TooManyRequestsError,
} from "@/features/chart/binance";
import {
  type LiveCandles,
  type LiveStatus,
  NO_LIVE_CANDLES,
  withNewerVersions,
} from "@/features/chart/engine/live/live-candles";
import {
  type ConnectedChart,
  LiveConnection,
} from "@/features/chart/engine/live/live-connection";
import { candleStart } from "@/features/chart/timeframes";

/** How long it can be connecting before it counts as lost, so a quick switch says nothing. */
const PATIENCE_MS = 3000;
const RETRY_WAITS_MS = [1000, 2000, 4000, 8000, 16_000, 30_000];
const SLOW_DOWN_WAIT_MS = 60_000;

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
  private liveCandles = NO_LIVE_CANDLES;
  private connection: LiveConnection | null = null;
  private failedTryCount = 0;
  private readonly closeController = new AbortController();
  private patienceTimer: ReturnType<typeof setTimeout> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly chart: ConnectedChart,
    private readonly memory: FeedMemory,
    private readonly onChange: (liveCandles: LiveCandles) => void,
  ) {
    this.startPatienceTimer();
  }

  /** Does nothing the second time. */
  connect(): void {
    if (this.connection || this.retryTimer) {
      return;
    }

    const { signal } = this.closeController;
    window.addEventListener("offline", () => this.onOffline(), { signal });
    window.addEventListener("online", () => this.retryNow(), { signal });
    document.addEventListener(
      "visibilitychange",
      () => this.onVisibilityChange(),
      { signal },
    );
    if (this.isToldToSlowDown) {
      this.retryAfter(0);
    } else {
      this.openConnection();
    }
  }

  close(): void {
    this.closeController.abort();
    this.connection?.close();
    clearTimeout(this.patienceTimer);
    clearTimeout(this.retryTimer);
  }

  private openConnection(): void {
    this.connection = new LiveConnection(this.chart, {
      onCaughtUp: (candles, coveredFrom, knownUntil) =>
        this.onCaughtUp(candles, coveredFrom, knownUntil),
      onCandle: (candle, knownUntil) => this.onCandle(candle, knownUntil),
      onOverdue: () => this.onOverdue(),
      onAlive: () => this.onAlive(),
      onLost: (error) => this.onLost(error),
    });
  }

  private onCaughtUp(
    candles: BinanceCandle[],
    coveredFrom: number,
    knownUntil: number,
  ): void {
    this.failedTryCount = 0;
    this.memory.patienceUntil = null;
    this.liveCandles = { ...this.liveCandles, status: "live" };
    this.addCandles(candles, coveredFrom, knownUntil);
  }

  private onCandle(candle: BinanceCandle, knownUntil: number): void {
    const { newestSavedMinute, timeframe } = this.chart;
    const unsavedFrom = candleStart(newestSavedMinute(), timeframe);
    // Candles left out once are gone, also if the chart goes back to what our server had saved earlier.
    const coveredFrom = Math.max(this.liveCandles.coveredFrom, unsavedFrom);
    this.addCandles([candle], coveredFrom, knownUntil);
  }

  private onOverdue(): void {
    this.memory.patienceUntil = null;
    this.changeStatus("connecting");
    this.startPatienceTimer();
  }

  private onAlive(): void {
    this.memory.patienceUntil = null;
    this.changeStatus("live");
  }

  /** Leaves out the ones before `coveredFrom`, or a chart that stays open for days would keep them all. */
  private addCandles(
    newCandles: BinanceCandle[],
    coveredFrom: number,
    knownUntil: number,
  ): void {
    const keptCandles = this.liveCandles.candles.filter(
      ({ openTime }) => openTime >= coveredFrom,
    );
    this.updateLiveCandles({
      candles: withNewerVersions(keptCandles, newCandles),
      coveredFrom,
      // After connecting again, an answer without a time can say less than we knew already.
      knownUntil: Math.max(this.liveCandles.knownUntil, knownUntil),
    });
  }

  private onLost(error?: unknown): void {
    this.connection?.close();
    if (this.liveCandles.status === "live") {
      this.memory.patienceUntil = Date.now();
      this.changeStatus("lost");
    }
    if (error instanceof TooManyRequestsError) {
      this.memory.slowDownUntil = Date.now() + SLOW_DOWN_WAIT_MS;
    }

    const usualWaitMs =
      RETRY_WAITS_MS[Math.min(this.failedTryCount, RETRY_WAITS_MS.length - 1)];
    this.failedTryCount += 1;
    this.retryAfter(usualWaitMs ?? 0);
  }

  private get isToldToSlowDown(): boolean {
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

  private onVisibilityChange(): void {
    if (document.visibilityState !== "visible") {
      return;
    }

    // The first try can come before our server's newer candles do, and the next one shouldn't take 30 seconds.
    this.failedTryCount = 0;
    this.retryNow();
    if (
      this.liveCandles.status === "live" &&
      this.connection?.isAnswerOverdue
    ) {
      this.connection.sendHeartbeat();
    }
  }

  private startPatienceTimer(): void {
    const { memory } = this;
    memory.patienceUntil ??= Date.now() + PATIENCE_MS;
    clearTimeout(this.patienceTimer);
    this.patienceTimer = setTimeout(() => {
      if (this.liveCandles.status === "connecting") {
        this.changeStatus("lost");
      }
    }, memory.patienceUntil - Date.now());
  }

  private changeStatus(status: LiveStatus): void {
    if (this.liveCandles.status !== status) {
      this.updateLiveCandles({ status });
    }
  }

  private updateLiveCandles(changes: Partial<LiveCandles>): void {
    this.liveCandles = { ...this.liveCandles, ...changes };
    this.onChange(this.liveCandles);
  }
}
