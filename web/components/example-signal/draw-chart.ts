import {
  CANDLES_BEFORE_ENTRY,
  type Candle,
  ENTRY,
  RANGE,
  STOP,
  TARGET,
} from "@/components/example-signal/candles";
import {
  ENDS_AT,
  type Moment,
  OPENS_AT,
} from "@/components/example-signal/timeline";

export type Point = { x: number; y: number };

/**
 * - `landing`: the whole graph.
 * - `beside-form`: fewer and fainter candles before the trade, so it stays calm next to the form.
 * - `behind-form`: no prices or names, because the form covers most of it.
 */
export type ChartLayout = "landing" | "beside-form" | "behind-form";

export type Scene = {
  moment: Moment;
  /** How many candles there will be after the entry, to keep room for them. */
  candlesAfterCount: number;
  layout: ChartLayout;
  width: number;
  height: number;
  pixelRatio: number;
  pointer: Point | null;
  /** The value of a colour in `globals.css`, such as `target`. */
  color: (name: string) => string;
  fontFamily: string;
};

/** What every part of the drawing needs: the scene, and where prices and candles go. */
type Drawing = Scene & {
  pen: CanvasRenderingContext2D;
  isSmall: boolean;
  /** Everything right of this is the price axis. */
  plotWidth: number;
  axisWidth: number;
  slotWidth: number;
  /** Where the trade starts. */
  entryX: number;
  firstCandle: number;
  /** Without the ones that would fall off the bottom. */
  gridPrices: number[];
  yOf: (price: number) => number;
  priceAt: (y: number) => number;
};

const SMALL_WIDTH = 520;
const TOP_PRICE = TARGET + 390;
const SPACE_BELOW = 330;
const GRID_PRICES = [87_600, 91_200];
const EMPTY_SLOTS_AT_END = 2;
const MOST_CANDLES_BESIDE_FORM = 34;
const PLAN_OPENS_SECONDS = 0.7;
const LEVELS_APPEAR_AT = OPENS_AT + 0.4;
const LEVELS_APPEAR_SECONDS = 0.4;
const RING_SECONDS = 0.8;

/** Draws one moment of the example on the canvas, from scratch. */
export function drawChart(pen: CanvasRenderingContext2D, scene: Scene) {
  const drawing = arrange(pen, scene);

  pen.setTransform(scene.pixelRatio, 0, 0, scene.pixelRatio, 0, 0);
  pen.clearRect(0, 0, scene.width, scene.height);

  drawGrid(drawing);
  drawRange(drawing);
  drawPlan(drawing);
  drawCandles(drawing);
  drawEntryRing(drawing);
  if (scene.layout !== "behind-form") {
    drawPriceTag(drawing);
    drawGridPrices(drawing);
  }
  drawLastPrice(drawing);
  drawCrosshair(drawing);
}

function arrange(pen: CanvasRenderingContext2D, scene: Scene): Drawing {
  const isSmall = scene.width < SMALL_WIDTH;
  const axisWidth = scene.layout === "behind-form" ? 0 : isSmall ? 66 : 84;
  const plotWidth = scene.width - axisWidth;

  const slotsAfter = scene.candlesAfterCount + EMPTY_SLOTS_AT_END;
  const room = Math.floor(plotWidth / (isSmall ? 7.5 : 9)) - slotsAfter;
  const mostCandles =
    scene.layout === "beside-form"
      ? MOST_CANDLES_BESIDE_FORM
      : CANDLES_BEFORE_ENTRY.length;
  const beforeCount = Math.max(RANGE.candleCount, Math.min(mostCandles, room));
  const slotWidth = plotWidth / (beforeCount + slotsAfter);

  const lows = CANDLES_BEFORE_ENTRY.slice(-beforeCount).map(([, , low]) => low);
  const bottomPrice = Math.min(STOP, ...lows) - SPACE_BELOW;
  const pixelsPerDollar = scene.height / (TOP_PRICE - bottomPrice);

  return {
    ...scene,
    pen,
    isSmall,
    plotWidth,
    axisWidth,
    slotWidth,
    entryX: beforeCount * slotWidth,
    firstCandle: CANDLES_BEFORE_ENTRY.length - beforeCount,
    gridPrices: GRID_PRICES.filter((price) => price > bottomPrice),
    yOf: (price) => (TOP_PRICE - price) * pixelsPerDollar,
    priceAt: (y) => TOP_PRICE - y / pixelsPerDollar,
  };
}

function drawGrid(drawing: Drawing) {
  for (const price of drawing.gridPrices) {
    drawLevel(drawing, price, {
      from: price > ENTRY ? drawing.entryX : 0,
      color: drawing.color("line"),
    });
  }
}

/** The box around the sideways prices. */
function drawRange(drawing: Drawing) {
  const { pen, entryX, slotWidth, yOf, color } = drawing;
  const from = entryX - RANGE.candleCount * slotWidth;
  const top = yOf(RANGE.high);

  pen.fillStyle = seeThrough(color("accent"), 11);
  pen.fillRect(from, top, entryX - from, yOf(RANGE.low) - top);
  for (const price of [RANGE.high, RANGE.low]) {
    drawLevel(drawing, price, {
      from,
      to: entryX,
      color: seeThrough(color("accent"), 60),
    });
  }
}

/** Entry, stop and target, with the space between them coloured. They unfold when the signal opens. */
function drawPlan(drawing: Drawing) {
  const { pen, moment, plotWidth, slotWidth, entryX, color } = drawing;
  if (moment.status === "watching") {
    return;
  }

  const opened = easeOut(part(moment.clock - OPENS_AT, PLAN_OPENS_SECONDS));
  drawZone(drawing, TARGET, color("target"), opened);
  drawZone(drawing, STOP, color("stop"), opened);
  const entryFrom = entryX - slotWidth;
  drawLevel(drawing, ENTRY, {
    from: entryFrom,
    to: entryFrom + (plotWidth - entryFrom) * opened,
    color: color("accent"),
    thickness: 2,
  });

  pen.globalAlpha = part(
    moment.clock - LEVELS_APPEAR_AT,
    LEVELS_APPEAR_SECONDS,
  );
  drawLevel(drawing, TARGET, {
    from: entryX,
    color: color("target"),
    thickness: 2,
  });
  drawLevel(drawing, STOP, {
    from: entryX,
    color: color("stop"),
    thickness: 2,
    dash: [5, 4],
  });
  if (drawing.layout !== "behind-form") {
    drawPill(drawing, drawing.yOf(TARGET), color("target"), color("page"));
    drawPill(drawing, drawing.yOf(ENTRY), color("accent"), color("page"));
    drawPill(drawing, drawing.yOf(STOP), color("stop"), color("page"));
    drawPlanNames(drawing);
  }
  pen.globalAlpha = 1;
}

function drawZone(
  { pen, entryX, plotWidth, yOf }: Drawing,
  price: number,
  color: string,
  opened: number,
) {
  const shade = pen.createLinearGradient(0, yOf(ENTRY), 0, yOf(price));
  shade.addColorStop(0, seeThrough(color, 8));
  shade.addColorStop(1, seeThrough(color, 28));
  pen.fillStyle = shade;
  pen.fillRect(
    entryX,
    yOf(ENTRY),
    plotWidth - entryX,
    (yOf(price) - yOf(ENTRY)) * opened,
  );
}

function drawPlanNames(drawing: Drawing) {
  const { pen, entryX, plotWidth, yOf, color } = drawing;
  pen.font = fontOf(drawing, drawing.isSmall ? 13 : 15);

  pen.textBaseline = "top";
  pen.textAlign = "left";
  pen.fillStyle = color("target");
  pen.fillText("Target", entryX + 8, yOf(TARGET) + 7);

  pen.textAlign = "right";
  pen.fillStyle = color("accent");
  pen.fillText("Entry", plotWidth - 8, yOf(ENTRY) + 7);

  pen.textBaseline = "bottom";
  pen.fillStyle = color("stop");
  pen.fillText("Stop", plotWidth - 8, yOf(STOP) - 5);
}

function drawCandles(drawing: Drawing) {
  const { pen, moment, firstCandle, entryX, slotWidth } = drawing;
  const rangeStart = CANDLES_BEFORE_ENTRY.length - RANGE.candleCount;
  const breakout = CANDLES_BEFORE_ENTRY.length - 1;

  moment.candlesBefore.forEach((candle, index) => {
    if (index < firstCandle) {
      return;
    }
    if (drawing.layout === "beside-form" && index < breakout) {
      pen.globalAlpha = index < rangeStart ? 0.42 : 0.72;
    }
    drawCandle(drawing, candle, (index - firstCandle + 0.5) * slotWidth);
    pen.globalAlpha = 1;
  });

  moment.candlesAfter.forEach((candle, index) => {
    drawCandle(drawing, candle, entryX + (index + 0.5) * slotWidth);
  });
}

function drawCandle(
  { pen, slotWidth, yOf, color }: Drawing,
  [open, high, low, close]: Candle,
  x: number,
) {
  const bodyWidth = Math.max(3, Math.round(slotWidth * 0.58));
  const bodyHeight = Math.max(1.5, Math.abs(yOf(open) - yOf(close)));
  pen.fillStyle = color(close >= open ? "candle-up" : "candle-down");
  pen.strokeStyle = pen.fillStyle;
  pen.lineWidth = Math.max(1, slotWidth * 0.09);

  pen.beginPath();
  pen.moveTo(x, yOf(high));
  pen.lineTo(x, yOf(low));
  pen.stroke();
  pen.fillRect(
    x - bodyWidth / 2,
    yOf(Math.max(open, close)),
    bodyWidth,
    bodyHeight,
  );
}

/** One ring that spreads from the entry when the signal opens. */
function drawEntryRing({
  pen,
  moment,
  entryX,
  slotWidth,
  yOf,
  color,
}: Drawing) {
  const spread = (moment.clock - OPENS_AT) / RING_SECONDS;
  if (spread <= 0 || spread >= 1) {
    return;
  }
  pen.globalAlpha = 1 - spread;
  pen.strokeStyle = color("accent");
  pen.lineWidth = 2;
  pen.beginPath();
  pen.arc(
    entryX - slotWidth / 2,
    yOf(ENTRY),
    4 + 70 * easeOut(spread),
    0,
    2 * Math.PI,
  );
  pen.stroke();
  pen.globalAlpha = 1;
}

function drawPriceTag(drawing: Drawing) {
  const { pen, moment, slotWidth, yOf, color } = drawing;
  pen.globalAlpha = clearOf(drawing, moment.price, planPrices(moment));
  if (moment.clock < ENDS_AT) {
    drawLevel(drawing, moment.price, {
      from: lastCandleX(drawing) + slotWidth / 2,
      color: color("soft"),
      dash: [2, 4],
    });
  }
  drawPill(drawing, yOf(moment.price), color("ink"), color("page"));
  pen.globalAlpha = 1;
}

function drawGridPrices(drawing: Drawing) {
  const { pen, moment, pointer, plotWidth, axisWidth, yOf, color } = drawing;
  const others = [moment.price, ...planPrices(moment)];
  if (pointer) {
    others.push(drawing.priceAt(pointer.y));
  }

  for (const price of drawing.gridPrices) {
    pen.globalAlpha = clearOf(drawing, price, others);
    pen.font = fontOf(drawing, drawing.isSmall ? 13 : 14, 500);
    pen.fillStyle = color("soft");
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.fillText(formatPrice(price), plotWidth + axisWidth / 2, yOf(price));
  }
  pen.globalAlpha = 1;
}

/** A dot on the last price, once the animation has finished. */
function drawLastPrice(drawing: Drawing) {
  const { pen, moment, isSmall, yOf, color } = drawing;
  if (moment.clock < ENDS_AT) {
    return;
  }
  pen.fillStyle = color(moment.status === "target" ? "target" : "ink");
  pen.beginPath();
  pen.arc(
    lastCandleX(drawing),
    yOf(moment.price),
    isSmall ? 4.5 : 5.5,
    0,
    2 * Math.PI,
  );
  pen.fill();
}

function drawCrosshair(drawing: Drawing) {
  const { pen, pointer, plotWidth, height, color } = drawing;
  if (!pointer || pointer.x >= plotWidth) {
    return;
  }

  drawLevel(drawing, drawing.priceAt(pointer.y), {
    from: 0,
    color: color("soft"),
    dash: [3, 4],
  });
  pen.setLineDash([3, 4]);
  pen.beginPath();
  pen.moveTo(pointer.x, 0);
  pen.lineTo(pointer.x, height);
  pen.stroke();
  pen.setLineDash([]);
  drawPill(drawing, pointer.y, color("raised"), color("ink"));
}

/** A horizontal line at a price. Goes to the price axis unless `to` says otherwise. */
function drawLevel(
  { pen, plotWidth, yOf }: Drawing,
  price: number,
  line: {
    from: number;
    to?: number;
    color: string;
    thickness?: number;
    dash?: number[];
  },
) {
  pen.strokeStyle = line.color;
  pen.lineWidth = line.thickness ?? 1;
  pen.setLineDash(line.dash ?? []);
  pen.beginPath();
  pen.moveTo(line.from, yOf(price));
  pen.lineTo(line.to ?? plotWidth, yOf(price));
  pen.stroke();
  pen.setLineDash([]);
}

/** The price at this height, in a coloured box on the axis. */
function drawPill(
  drawing: Drawing,
  y: number,
  color: string,
  textColor: string,
) {
  const { pen, plotWidth, axisWidth } = drawing;
  pen.fillStyle = color;
  pen.beginPath();
  pen.roundRect(plotWidth + 4, y - 12, axisWidth - 8, 24, 4);
  pen.fill();

  pen.font = fontOf(drawing, drawing.isSmall ? 13 : 15);
  pen.fillStyle = textColor;
  pen.textAlign = "center";
  pen.textBaseline = "middle";
  pen.fillText(
    formatPrice(drawing.priceAt(y)),
    plotWidth + axisWidth / 2,
    y + 1,
  );
}

function lastCandleX({ moment, firstCandle, slotWidth }: Drawing): number {
  const candleCount = moment.candlesBefore.length + moment.candlesAfter.length;
  return (candleCount - firstCandle - 0.5) * slotWidth;
}

function planPrices(moment: Moment): number[] {
  return moment.clock > LEVELS_APPEAR_AT ? [TARGET, ENTRY, STOP] : [];
}

/** 0 when a label at this price would sit on another one, 1 when it's clear, and a fade in between. */
function clearOf({ yOf }: Drawing, price: number, others: number[]): number {
  const distances = others.map((other) => Math.abs(yOf(other) - yOf(price)));
  return part(Math.min(...distances) - 20, 10);
}

function fontOf({ fontFamily }: Drawing, size: number, weight = 600): string {
  return `${weight} ${size}px ${fontFamily}`;
}

function formatPrice(price: number): string {
  return Math.round(price).toLocaleString("en-US");
}

function seeThrough(color: string, percent: number): string {
  return `color-mix(in srgb, ${color} ${percent}%, transparent)`;
}

/** How much of `whole` has passed, from 0 to 1. */
function part(passed: number, whole: number): number {
  return Math.max(0, Math.min(1, passed / whole));
}

function easeOut(progress: number): number {
  return 1 - (1 - progress) ** 3;
}
