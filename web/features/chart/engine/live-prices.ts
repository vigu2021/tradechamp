import type { ChartPlace } from "@/features/chart/engine/chart-place";
import type {
  LiveCandles,
  LiveStatus,
} from "@/features/chart/engine/live-candles";
import { type FeedMemory, LiveFeed } from "@/features/chart/engine/live-feed";
import type {
  LoadedCandles,
  LoadedView,
} from "@/features/chart/engine/loaded-candles";

/** From Binance, however old the candles on screen are. */
export type LivePrice = {
  instrumentId: number;
  /** Binance's exact text. */
  price: string;
  /** Every trade up to this moment is in it. */
  knownUntil: number;
  /** False once it can be an old one. A switch of timeframe has 3 seconds to connect again: the price is the same. */
  isLive: boolean;
};

type LivePricesChange = {
  liveStatus?: LiveStatus | "off";
  livePrice: LivePrice | null;
};

/** Binance's prices for the chart on screen: when to follow them, the newest one, and when its candles are drawn. */
export class LivePrices {
  private feed: LiveFeed | null = null;
  private readonly feedMemory: FeedMemory = {
    patienceUntil: null,
    slowDownUntil: 0,
  };
  private isInstrumentRemoved = false;
  private livePrice: LivePrice | null = null;
  /** The newest live candles, while the canvas isn't ready for them. */
  private candlesToDraw: LiveCandles | null = null;

  constructor(
    private readonly loaded: LoadedCandles,
    private readonly place: ChartPlace,
    private readonly onChange: (change: LivePricesChange) => void,
  ) {}

  /** For another coin or timeframe. The price stays: it is the same on every timeframe. */
  startOver(): void {
    this.close();
    this.loaded.setLiveCandles(null);
  }

  /** For another coin, after `startOver`. */
  forgetInstrument(): void {
    this.isInstrumentRemoved = false;
    this.feedMemory.patienceUntil = null;
    this.livePrice = null;
    this.onChange({ livePrice: null });
  }

  refresh(isInstrumentRemoved: boolean): void {
    this.isInstrumentRemoved = isInstrumentRemoved;
    this.openOrTurnOff();
  }

  openOrTurnOff(): void {
    const { view } = this.loaded;
    if (view?.instrument.isTrading && !this.isInstrumentRemoved) {
      this.open(view);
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
    this.candlesToDraw = null;
  }

  private open({ instrument, timeframe }: LoadedView): void {
    if (!this.feed) {
      this.feed = new LiveFeed(
        {
          symbol: instrument.symbol,
          timeframe,
          newestSavedMinute: () => this.loaded.newestSavedMinute,
        },
        this.feedMemory,
        (liveCandles) => this.onLiveCandles(liveCandles, instrument.id),
      );
      this.onChange({ liveStatus: "connecting", livePrice: this.livePrice });
    }
    this.connect();
  }

  /** The last price and candles stay, but no longer count as live. */
  private turnOff(): void {
    this.close();
    this.feedMemory.patienceUntil = null;
    this.loaded.markLiveCandlesAsLost();
    this.livePrice = this.livePrice && { ...this.livePrice, isLive: false };
    this.onChange({ liveStatus: "off", livePrice: this.livePrice });
  }

  /** The price doesn't wait for the canvas: in a hidden tab that stops drawing, and the tab's title has the price. */
  private onLiveCandles(liveCandles: LiveCandles, instrumentId: number): void {
    this.livePrice = this.livePriceFrom(liveCandles, instrumentId);
    this.onChange({
      liveStatus: liveCandles.status,
      livePrice: this.livePrice,
    });

    const isDrawingPlanned = this.candlesToDraw !== null;
    this.candlesToDraw = liveCandles;
    if (!isDrawingPlanned) {
      void this.drawOnceSettled();
    }
  }

  /** Until the feed has candles, the price stays the one from the feed before it. */
  private livePriceFrom(
    { status, candles, knownUntil }: LiveCandles,
    instrumentId: number,
  ): LivePrice | null {
    const isLive = status === "live";
    const newestCandle = candles.at(-1);
    if (!newestCandle) {
      return this.livePrice && { ...this.livePrice, isLive };
    }

    const price = newestCandle.exact.close;
    return { instrumentId, price, knownUntil, isLive };
  }

  /** The library forgets where it was going if its candles change on the way. Only the newest version is drawn. */
  private async drawOnceSettled(): Promise<void> {
    await this.place.settled();
    const liveCandles = this.candlesToDraw;
    this.candlesToDraw = null;
    if (liveCandles) {
      this.loaded.setLiveCandles(liveCandles);
    }
  }
}
