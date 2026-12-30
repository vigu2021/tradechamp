import {
  type ChartCanvas,
  MAX_CANDLE_WIDTH,
  type VisibleRange,
} from "@/features/market-data/chart/engine/chart-canvas";
import type { LoadedCandles } from "@/features/market-data/chart/engine/loaded-candles";
import { TIMEFRAME_RULES } from "@/features/market-data/chart/timeframes";
import { clamp } from "@/lib/clamp";

const SPACE_AFTER_NEWEST = 5;
/** With wide candles on a phone, all of that space would push the candles off the screen. */
const MAX_SPACE_SHARE = 1 / 4;
/** Correcting the place can change the price axis, and that the place again. Some places the library never allows. */
const MAX_FITS = 3;

/** How much to show: candles of this width, or this many of them. */
export type Zoom = { candleWidth: number } | { candleCount: number };

/** How the chart shows its place for as long as nobody moves it, and how often it may still be corrected. */
type Placement = { zoom: Zoom; fitsLeft: number };

/** Where the library put the chart, which isn't always exactly where it was told to go. */
type Landing = { leftTime: number; spaceAfterNewest: number };

type PlacedCanvas = Pick<
  ChartCanvas,
  "visibleRange" | "width" | "candleWidth" | "moveTo" | "settled"
>;

/** Where the chart belongs. Only a move by hand changes that: any other shift is the library's, and is corrected. */
export class ChartPlace {
  /** Null follows the newest candles. A time before the coin's history shows its first candle. */
  leftEdgeTime: number | null = null;
  /** Too few candles come after the left edge's time, so the newest ones are on screen until the chart is moved. */
  isFilledWithOlder = false;

  /** After a move the left edge can be anywhere in its candle: how far from the start, in candles. */
  private leftOffset = 0;
  private placement: Placement | null = null;
  /** The canvas was told to go to the placement and hasn't drawn it yet. */
  private isPlacing = false;
  /** Since the chart last stood still. Every other change on screen came from the library or from new candles. */
  private isMovedByHand = false;
  private landing: Landing | null = null;

  constructor(
    private readonly canvas: PlacedCanvas,
    private readonly loaded: LoadedCandles,
  ) {}

  get isFollowingNewest(): boolean {
    return this.leftEdgeTime === null || this.isFilledWithOlder;
  }

  /** The first candle on screen, also while following the newest. */
  get firstVisibleTime(): number | null {
    return this.currentLanding?.leftTime ?? null;
  }

  get currentZoom(): Zoom {
    return this.isPlacing && this.placement
      ? this.placement.zoom
      : { candleWidth: this.canvas.candleWidth };
  }

  /** A young coin's candles, which stay at the left until they fill the screen. */
  get isShowingWholeHistory(): boolean {
    const { visibleRange } = this.canvas;
    return (
      !this.isMovedByHand &&
      this.isFollowingNewest &&
      this.loaded.hasOldest &&
      visibleRange !== null &&
      visibleRange.from <= 0
    );
  }

  isNewestVisible({ to }: VisibleRange): boolean {
    return this.loaded.hasNewest && to >= this.loaded.candles.length - 1;
  }

  /** How many candles fit on screen with this zoom, within the timeframe's limits. */
  candleCountFor(zoom: Zoom): number {
    const { width } = this.canvas;
    const { minCandleWidth } =
      TIMEFRAME_RULES[this.loaded.view?.timeframe ?? "1h"];
    const wantedCandles =
      "candleCount" in zoom ? zoom.candleCount : width / zoom.candleWidth;
    return clamp(
      wantedCandles,
      width / MAX_CANDLE_WIDTH,
      width / minCandleWidth,
    );
  }

  /** For another view. */
  startOver(leftEdgeTime: number | null): void {
    this.leftEdgeTime = leftEdgeTime;
    this.isFilledWithOlder = false;
    this.leftOffset = 0;
    this.placement = null;
    this.isPlacing = false;
  }

  /** Returns the range to send the canvas to. Nobody moved the chart, so the remembered time stays. */
  startPlacing(zoom: Zoom, fitsLeft = MAX_FITS): VisibleRange {
    this.placement = { zoom, fitsLeft };
    this.isPlacing = true;
    this.isMovedByHand = false;
    return this.rangeToShow(this.candleCountFor(zoom));
  }

  putBack(zoom: Zoom): void {
    this.canvas.moveTo(this.startPlacing(zoom));
  }

  /** Resolves once the chart is drawn where it belongs, or as close as the library allows. */
  async settled(): Promise<void> {
    for (let i = 0; i <= MAX_FITS && this.isPlacing; i++) {
      await this.canvas.settled();
    }
  }

  /** Other candles can shift the chart again. */
  allowNewFits(): void {
    if (this.placement) {
      this.placement.fitsLeft = MAX_FITS;
    }
  }

  startMoveByHand(): void {
    this.isMovedByHand = true;
  }

  moveByCandles(candleCount: number): void {
    const { visibleRange } = this.canvas;
    if (visibleRange) {
      this.moveByHand({
        from: visibleRange.from + candleCount,
        to: visibleRange.to + candleCount,
      });
    }
  }

  moveByScreens(screens: number): void {
    const { visibleRange } = this.canvas;
    if (!this.loaded.isDrawn || !visibleRange) {
      return;
    }

    const screen = visibleRange.to - visibleRange.from;
    const step = clamp(
      screens * screen,
      -0.5 - visibleRange.from,
      Math.max(0, this.loaded.candles.length - 0.5 - visibleRange.to),
    );
    this.moveByCandles(step);
  }

  zoomBy(factor: number): void {
    const { visibleRange } = this.canvas;
    if (!this.loaded.isDrawn || !visibleRange) {
      return;
    }

    const screen = visibleRange.to - visibleRange.from;
    const newScreen = this.candleCountFor({ candleCount: screen * factor });
    if (this.isFilledWithOlder) {
      this.putBack({ candleCount: newScreen });
      return;
    }
    const from = this.leftAfterZoom(visibleRange, newScreen);
    this.moveByHand({ from, to: from + newScreen });
  }

  /** The canvas drew the chart somewhere. Returns whether that is a new place, chosen by hand. */
  onView(): boolean {
    const wasPlacing = this.isPlacing;
    this.isPlacing = false;
    if (!this.loaded.isDrawn) {
      return false;
    }
    if (this.isMovedByHand) {
      return this.rememberLeftEdge(wasPlacing);
    }

    this.correctPlace();
    return false;
  }

  /** From now on the chart belongs where it was moved to. Following the newest, the library keeps it in place. */
  onRest({ from }: VisibleRange): void {
    if (!this.isMovedByHand) {
      return;
    }

    this.isMovedByHand = false;
    if (this.leftEdgeTime === null) {
      this.placement = null;
      return;
    }

    const leftIndex = this.loaded.indexHolding(this.leftEdgeTime);
    const offset = from - (leftIndex - 0.5);
    // Further away than that, it is still where the library put it.
    this.leftOffset = Math.abs(offset) <= 0.5 ? offset : this.leftOffset;
    this.placement = { zoom: this.currentZoom, fitsLeft: MAX_FITS };
  }

  private leftAfterZoom({ from, to }: VisibleRange, newScreen: number): number {
    const screen = to - from;
    const newestIndex = this.loaded.candles.length - 1;
    const isMostlyEmpty = to - newestIndex > screen / 2;
    if (isMostlyEmpty) {
      // Zooming in stays at the candles on the left, and zooming out shows older ones.
      return newScreen < screen ? from : to - newScreen;
    }
    if (this.isFollowingNewest) {
      const maxSpace = newScreen * MAX_SPACE_SHARE;
      return Math.min(to, newestIndex + maxSpace) - newScreen;
    }
    return from + (screen - newScreen) / 2;
  }

  private moveByHand(range: VisibleRange): void {
    this.isMovedByHand = true;
    this.canvas.moveTo(range);
  }

  /** The remembered time at the left, or the newest candles at the right. */
  private rangeToShow(candleCount: number): VisibleRange {
    if (this.leftEdgeTime !== null && !this.isFilledWithOlder) {
      const leftIndex = this.loaded.indexHolding(this.leftEdgeTime);
      const from = leftIndex - 0.5 + this.leftOffset;
      return { from, to: from + candleCount };
    }
    const space = Math.min(SPACE_AFTER_NEWEST, candleCount * MAX_SPACE_SHARE);
    const newestTo = this.loaded.candles.length - 1 + space;
    // A young coin's candles start at the left.
    const from = Math.max(-0.5, newestTo - candleCount);
    return { from, to: from + candleCount };
  }

  /** Keeps the remembered time until the chart is moved, so switching there and back is exact. */
  private rememberLeftEdge(wasPlacing: boolean): boolean {
    const { visibleRange } = this.canvas;
    const landing = this.currentLanding;
    if (!visibleRange || !landing) {
      return false;
    }
    if (wasPlacing) {
      // It was moved before we could see where it landed.
      this.landing =
        this.placement && this.isAt(this.placement) ? landing : null;
    }
    if (this.leftEdgeTime !== null && !this.isMovedTo(landing)) {
      return false;
    }

    this.isFilledWithOlder = false;
    this.leftEdgeTime = this.isNewestVisible(visibleRange)
      ? null
      : landing.leftTime;
    this.landing = landing;
    return true;
  }

  private isMovedTo({ leftTime, spaceAfterNewest }: Landing): boolean {
    if (!this.landing) {
      return true;
    }
    const movedCandles = this.isFilledWithOlder
      ? spaceAfterNewest - this.landing.spaceAfterNewest
      : this.loaded.indexHolding(leftTime) -
        this.loaded.indexHolding(this.landing.leftTime);
    // The library rounds to whole pixels, which can hold two of the thinnest daily candles.
    return Math.abs(movedCandles) * this.canvas.candleWidth > 1;
  }

  /** The library's own limits and a wider price axis can shift the chart. */
  private correctPlace(): void {
    const { placement } = this;
    if (placement && placement.fitsLeft > 0 && !this.isAt(placement)) {
      const { zoom, fitsLeft } = placement;
      this.canvas.moveTo(this.startPlacing(zoom, fitsLeft - 1));
    } else {
      this.landing = this.currentLanding;
    }
  }

  private isAt({ zoom }: Placement): boolean {
    const { visibleRange, candleWidth } = this.canvas;
    const wantedRange = this.rangeToShow(this.candleCountFor(zoom));
    return (
      visibleRange !== null &&
      Math.abs(visibleRange.from - wantedRange.from) * candleWidth <= 1 &&
      Math.abs(visibleRange.to - wantedRange.to) * candleWidth <= 1
    );
  }

  private get currentLanding(): Landing | null {
    const { visibleRange } = this.canvas;
    const { candles } = this.loaded;
    const leftCandle = visibleRange && candles[firstIndexIn(visibleRange)];
    return leftCandle
      ? {
          leftTime: leftCandle.openTime,
          spaceAfterNewest: visibleRange.to - candles.length,
        }
      : null;
  }
}

function firstIndexIn({ from }: VisibleRange): number {
  return Math.max(0, Math.round(from + 0.5));
}
