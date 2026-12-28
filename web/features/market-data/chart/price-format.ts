import type { Candle } from "@/features/market-data/types";

/** More than any price on the axis needs. The numbers it draws with aren't exact past this anyway. */
const MAX_AXIS_DECIMALS = 12;
const THOUSANDS = /\B(?=(\d{3})+$)/g;

const COMPACT_VOLUME = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 2,
});

/** "49249.96" has 2. */
export function decimalsIn(priceText: string): number {
  return priceText.split(".")[1]?.length ?? 0;
}

export function mostDecimalsIn(candles: readonly Candle[]): number {
  return candles.reduce(
    (most, { exact }) =>
      Math.max(
        most,
        decimalsIn(exact.open),
        decimalsIn(exact.high),
        decimalsIn(exact.low),
        decimalsIn(exact.close),
      ),
    0,
  );
}

/** The API's exact text made readable: "49249.9" with 2 decimals becomes "49,249.90". */
export function formatExactPrice(priceText: string, decimals: number): string {
  const [whole = "", fraction = ""] = priceText.split(".");
  const groupedWhole = whole.replace(THOUSANDS, ",");
  return decimals === 0 && fraction === ""
    ? groupedWhole
    : `${groupedWhole}.${fraction.padEnd(decimals, "0")}`;
}

/** What the price axis writes, and the smallest step it can show. */
export function axisPriceFormat(decimals: number) {
  const axisDecimals = Math.min(decimals, MAX_AXIS_DECIMALS);
  const numberFormat = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: axisDecimals,
    maximumFractionDigits: axisDecimals,
  });
  return {
    type: "custom" as const,
    minMove: 10 ** -axisDecimals,
    // The axis goes on below the candles, where the volume is.
    formatter: (price: number) => (price < 0 ? "" : numberFormat.format(price)),
  };
}

export function formatVolume(volume: number): string {
  return COMPACT_VOLUME.format(volume);
}

/** 100 to 101.5 is "+1.50%". */
export function formatChange(from: number, to: number): string {
  const percent = ((to - from) / from) * 100;
  const sign = percent >= 0 ? "+" : "-";
  return `${sign}${Math.abs(percent).toFixed(2)}%`;
}
