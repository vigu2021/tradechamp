import { describe, expect, it } from "vitest";

import {
  axisPriceFormat,
  decimalsIn,
  formatChange,
  formatExactPrice,
  formatVolume,
  mostDecimalsIn,
} from "@/features/market-data/chart/price-format";
import { candle } from "@/tests/features/market-data/builders";

describe("decimals", () => {
  it.each([
    ["49249.96", 2],
    ["0.00000063", 8],
    ["50000", 0],
  ])("%s has %i", (price, decimals) => {
    expect(decimalsIn(price)).toBe(decimals);
  });

  it("uses the longest price of all the candles", () => {
    expect(mostDecimalsIn([candle(1, "1.5"), candle(2, "1.125")])).toBe(3);
    expect(mostDecimalsIn([])).toBe(0);
  });
});

describe("formatExactPrice", () => {
  it.each([
    ["49249.9", 2, "49,249.90"],
    ["50000", 2, "50,000.00"],
    ["50000", 0, "50,000"],
    ["0.00000063", 8, "0.00000063"],
    ["1234567.1234567", 7, "1,234,567.1234567"],
  ])("writes %s with %i decimals", (price, decimals, text) => {
    expect(formatExactPrice(price, decimals)).toBe(text);
  });
});

describe("the price axis", () => {
  it("shows small prices in full", () => {
    const { formatter, minMove } = axisPriceFormat(8);

    expect(formatter(0.0000038)).toBe("0.00000380");
    expect(minMove).toBeCloseTo(1e-8, 12);
  });

  it("writes nothing below zero, where the volume is", () => {
    expect(axisPriceFormat(2).formatter(-10_000)).toBe("");
  });

  it("copes with more decimals than it can draw", () => {
    expect(axisPriceFormat(18).minMove).toBeCloseTo(1e-12, 15);
  });
});

it.each([
  [100, 101.5, "+1.50%"],
  [100, 98.25, "-1.75%"],
  [100, 100, "+0.00%"],
])("formatChange from %d to %d", (from, to, text) => {
  expect(formatChange(from, to)).toBe(text);
});

it("shortens volume", () => {
  expect(formatVolume(1_234_567)).toBe("1.23M");
});
