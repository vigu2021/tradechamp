import {
  type BinanceCandle,
  heartbeatMessage,
  listBinanceCandles,
  MAX_BINANCE_CANDLES,
  openCandleStream,
  readStreamMessage,
  type StreamMessage,
} from "@/features/chart/binance";
import { candleStart, TIMEFRAME_RULES } from "@/features/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

const CONNECT_TIMEOUT_MS = 10_000;
const HEARTBEAT_EVERY_MS = 10_000;
const HEARTBEAT_TIMEOUT_MS = 5000;

export type ConnectedChart = {
  symbol: string;
  timeframe: Timeframe;
  /** The newest minute our server gave us: Binance's candles go on from there. */
  newestSavedMinute: () => number;
};

type LiveConnectionEvents = {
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
export class LiveConnection {
  private readonly socket: WebSocket;
  private readonly closeController = new AbortController();
  /** What arrives before the older candles has to wait, or it would be drawn after a hole. Null once they are there. */
  private heldCandles: BinanceCandle[] | null = [];
  private heldKnownUntil = 0;
  private lastAnswerTime = 0;
  private heartbeatId = 0;
  /** For connecting at first, and then for the next heartbeat or its answer. */
  private timer: ReturnType<typeof setTimeout> | undefined;
  private timerEndTime = 0;

  constructor(
    private readonly chart: ConnectedChart,
    private readonly events: LiveConnectionEvents,
  ) {
    this.socket = openCandleStream(chart.symbol, chart.timeframe);
    this.startTimer(() => events.onLost(), CONNECT_TIMEOUT_MS);

    const { signal } = this.closeController;
    this.socket.addEventListener("open", () => this.catchUp(), { signal });
    this.socket.addEventListener("close", () => events.onLost(), { signal });
    this.socket.addEventListener(
      "message",
      ({ data }) => this.onMessage(data),
      { signal },
    );
  }

  /** Whether an answer should have come by now, if the device was awake. */
  get isAnswerOverdue(): boolean {
    return (
      Date.now() - this.lastAnswerTime >
      HEARTBEAT_EVERY_MS + HEARTBEAT_TIMEOUT_MS
    );
  }

  close(): void {
    this.closeController.abort();
    clearTimeout(this.timer);
    this.socket.close();
  }

  sendHeartbeat(): void {
    if (this.isAnswerOverdue) {
      this.events.onOverdue();
    }
    this.heartbeatId += 1;
    this.socket.send(heartbeatMessage(this.heartbeatId));
    this.startTimer(() => this.events.onLost(), HEARTBEAT_TIMEOUT_MS);
  }

  private async catchUp(): Promise<void> {
    const { symbol, timeframe, newestSavedMinute } = this.chart;
    const { signal } = this.closeController;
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
    const isAnyCandleMissing =
      firstCandle?.openTime !== start || candles.length >= MAX_BINANCE_CANDLES;
    if (!newestCandle || isAnyCandleMissing || this.isTimerLate) {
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
      Math.max(this.heldKnownUntil, newestCandle.openTime),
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
      // The last message of a candle can come after the first one of the next.
      this.heldKnownUntil = Math.max(this.heldKnownUntil, knownUntil);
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

  private startTimer(onTimeUp: () => void, waitMs: number): void {
    clearTimeout(this.timer);
    this.timer = setTimeout(onTimeUp, waitMs);
    this.timerEndTime = Date.now() + waitMs;
  }

  /** After a sleep, an answer from before it can arrive ahead of the timer that should have given up on it. */
  private get isTimerLate(): boolean {
    return Date.now() > this.timerEndTime;
  }
}
