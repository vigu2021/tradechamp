import type { ChartPlace } from "@/features/chart/engine/canvas/chart-place";
import type {
  LiveMinutes,
  LiveStatus,
} from "@/features/chart/engine/live/live-candles";
import { LiveFeed } from "@/features/chart/engine/live/live-feed";
import type { LiveSocket } from "@/features/chart/engine/live/live-socket";
import type { LoadedCandles } from "@/features/chart/engine/saved/loaded-candles";
import type { Candle } from "@/features/chart/types";

/** The newest one, however old the candles on screen are. */
export type LivePrice = {
  instrumentId: number;
  /** Binance's exact text. */
  price: string;
  /** When the minute it is from opened. */
  minute: number;
  /** False once it can be an old one. */
  isLive: boolean;
};

type LivePricesChange = {
  liveStatus?: LiveStatus | "off";
  livePrice: LivePrice | null;
};

/** The live prices of the coin on screen: when to follow them, the newest one, and when its minutes are drawn. */
export class LivePrices {
  private feed: LiveFeed | null = null;
  private livePrice: LivePrice | null = null;
  /** The newest live minutes, while the canvas isn't ready for them. */
  private minutesToDraw: readonly Candle[] | null = null;

  constructor(
    private readonly liveSocket: LiveSocket,
    private readonly loaded: LoadedCandles,
    private readonly place: ChartPlace,
    private readonly onChange: (change: LivePricesChange) => void,
  ) {}

  /** For another coin. Another timeframe goes on with the same prices. */
  startOver(): void {
    this.close();
    this.loaded.setLiveMinutes(null);
    this.livePrice = null;
  }

  openOrTurnOff(): void {
    const { view } = this.loaded;
    if (view?.instrument.isTrading) {
      this.open(view.instrument.id);
    } else {
      this.turnOff();
    }
  }

  /** Does nothing until there are saved candles to go on from. */
  connect(): void {
    if (this.loaded.isDrawn) {
      this.feed?.connect();
    }
  }

  close(): void {
    this.feed?.close();
    this.feed = null;
    this.minutesToDraw = null;
  }

  private open(instrumentId: number): void {
    if (!this.feed) {
      this.feed = new LiveFeed(this.liveSocket, instrumentId, (live) =>
        this.onLiveMinutes(live, instrumentId),
      );
      this.onChange({ liveStatus: "connecting", livePrice: this.livePrice });
    }
    this.connect();
  }

  /** The last price and minutes stay, but no longer count as live. */
  private turnOff(): void {
    this.close();
    this.livePrice = this.livePrice && { ...this.livePrice, isLive: false };
    this.onChange({ liveStatus: "off", livePrice: this.livePrice });
  }

  /** The price doesn't wait for the canvas: in a hidden tab that stops drawing, and the tab's title has the price. */
  private onLiveMinutes(
    { status, minutes }: LiveMinutes,
    instrumentId: number,
  ): void {
    const newestMinute = minutes.at(-1);
    if (!newestMinute) {
      // Nothing came yet, so what an earlier feed of this coin left stays.
      this.onChange({ liveStatus: status, livePrice: this.livePrice });
      return;
    }

    this.livePrice = {
      instrumentId,
      price: newestMinute.exact.close,
      minute: newestMinute.openTime,
      isLive: status === "live",
    };
    this.onChange({ liveStatus: status, livePrice: this.livePrice });

    const isDrawingPlanned = this.minutesToDraw !== null;
    this.minutesToDraw = minutes;
    if (!isDrawingPlanned) {
      void this.drawOnceSettled();
    }
  }

  /** The library forgets where it was going if its candles change on the way. Only the newest version is drawn. */
  private async drawOnceSettled(): Promise<void> {
    await this.place.settled();
    const minutes = this.minutesToDraw;
    this.minutesToDraw = null;
    if (minutes) {
      this.loaded.setLiveMinutes(minutes);
    }
  }
}
