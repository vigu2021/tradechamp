import type {
  ChartCanvas,
  VisibleRange,
} from "@/features/chart/engine/canvas/chart-canvas";
import type { LoadedCandles } from "@/features/chart/engine/saved/loaded-candles";
import { TIMEFRAME_RULES } from "@/features/chart/timeframes";

const SPACE_AFTER_NEWEST = 5;
/** With wide candles on a phone, all of that space would push the candles off the screen. */
const MAX_SPACE_SHARE = 1 / 4;
/** Correcting the place can change the price axis, and that the place again. Some places the library never allows. */
const MAX_FITS = 3;

/** How the chart shows its place for as long as nobody moves it, and how often it may still be corrected. */
type Placement = { candleWidth: number; fitsLeft: number };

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
  /** Other candles can have shifted the chart, and it isn't drawn with them yet. */
  private isMaybeShifted = false;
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

  get candleWidth(): number {
    return this.isPlacing && this.placement
      ? this.placement.candleWidth
      : this.canvas.candleWidth;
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

  /** The chart can be about to leave where it is now, for where it belongs. The next time it is drawn ends that. */
  get isOnItsWay(): boolean {
    return !this.isMovedByHand && (this.isPlacing || this.isMaybeShifted);
  }

  isNewestVisible({ to }: VisibleRange): boolean {
    return this.loaded.hasNewest && to >= this.loaded.candles.length - 1;
  }

  /**
   * How far the chart is from showing the newest candle where it belongs, in candles. Negative if more space than usual
   * comes after that candle. While it isn't loaded, this is about the last loaded one, without any space.
   */
  candlesToNewestPlace({ from, to }: VisibleRange): number {
    const rightEdge = this.loaded.hasNewest
      ? this.newestRightEdge(to - from)
      : this.loaded.candles.length - 0.5;
    return rightEdge - to;
  }

  /** How many candles of this width fit on screen, or of the smallest width the timeframe allows. */
  candleCountFor(candleWidth: number): number {
    const { width } = this.canvas;
    const { minCandleWidth } =
      TIMEFRAME_RULES[this.loaded.view?.timeframe ?? "1h"];
    return width / Math.max(candleWidth, minCandleWidth);
  }

  /** For another view. */
  startOver(leftEdgeTime: number | null): void {
    this.leftEdgeTime = leftEdgeTime;
    this.isFilledWithOlder = false;
    this.leftOffset = 0;
    this.placement = null;
    this.isPlacing = false;
    this.isMaybeShifted = false;
  }

  /** Returns the range to send the canvas to. Nobody moved the chart, so the remembered time stays. */
  startPlacing(candleWidth: number, fitsLeft = MAX_FITS): VisibleRange {
    this.placement = { candleWidth, fitsLeft };
    this.isPlacing = true;
    this.isMovedByHand = false;
    return this.rangeToShow(this.candleCountFor(candleWidth));
  }

  putBack(): void {
    this.canvas.moveTo(this.startPlacing(this.candleWidth));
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
      this.isMaybeShifted = true;
    }
  }

  startMoveByHand(): void {
    this.isMovedByHand = true;
  }

  /** The canvas drew the chart somewhere. Returns whether that is a new place, chosen by hand. */
  onView(): boolean {
    const wasPlacing = this.isPlacing;
    this.isPlacing = false;
    this.isMaybeShifted = false;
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
    this.placement = { candleWidth: this.candleWidth, fitsLeft: MAX_FITS };
  }

  /** The remembered time at the left, or the newest candles at the right. */
  private rangeToShow(candleCount: number): VisibleRange {
    if (this.leftEdgeTime !== null && !this.isFilledWithOlder) {
      const leftIndex = this.loaded.indexHolding(this.leftEdgeTime);
      const from = leftIndex - 0.5 + this.leftOffset;
      return { from, to: from + candleCount };
    }
    const newestTo = this.newestRightEdge(candleCount);
    // A young coin's candles start at the left.
    const from = Math.max(-0.5, newestTo - candleCount);
    return { from, to: from + candleCount };
  }

  private newestRightEdge(candleCount: number): number {
    const space = Math.min(SPACE_AFTER_NEWEST, candleCount * MAX_SPACE_SHARE);
    return this.loaded.candles.length - 1 + space;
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
      const { candleWidth, fitsLeft } = placement;
      this.canvas.moveTo(this.startPlacing(candleWidth, fitsLeft - 1));
    } else {
      this.landing = this.currentLanding;
    }
  }

  private isAt(placement: Placement): boolean {
    const { visibleRange, candleWidth } = this.canvas;
    const wantedRange = this.rangeToShow(
      this.candleCountFor(placement.candleWidth),
    );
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
