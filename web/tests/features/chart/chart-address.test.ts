import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  findChart,
  loadLastAddress,
  readAddress,
  writeAddress,
} from "@/features/chart/chart-address";
import { instrument } from "@/tests/support/coins";

const btc = instrument();
const eth = instrument({ id: 3, symbol: "ETHUSDT", baseAsset: "ETH" });

const read = (text: string) => readAddress(new URLSearchParams(text));

beforeEach(() => {
  window.history.replaceState(null, "", "/chart");
});

afterEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  vi.restoreAllMocks();
});

describe("the address", () => {
  it("reads back what it wrote", () => {
    writeAddress({ instrument: btc, timeframe: "4h" }, "same step");
    const text = window.location.search;

    expect(text).toBe("?coin=BTCUSDT&market=perp&timeframe=4h");
    expect(read(text)).toEqual({
      symbol: "BTCUSDT",
      market: "perp",
      timeframe: "4h",
    });
  });

  it("falls back for each part it can't read", () => {
    expect(read("coin=btcusdt&market=x&timeframe=2h")).toEqual({
      symbol: "BTCUSDT",
      market: "perp",
      timeframe: null,
    });
  });
});

describe("findChart", () => {
  const list = [eth, btc];

  it("opens the coin in the address, on 1h if it names no timeframe", () => {
    expect(findChart(read("coin=BTCUSDT&market=perp"), list, null)).toEqual({
      instrument: btc,
      timeframe: "1h",
    });
  });

  it("opens the coin in the address on the last chart's timeframe if it names none", () => {
    const lastAddress = read("coin=ETHUSDT&timeframe=4h");

    expect(findChart(read("coin=BTCUSDT"), list, lastAddress)).toEqual({
      instrument: btc,
      timeframe: "4h",
    });
  });

  it("opens the timeframe in the address, whatever the last chart's was", () => {
    const address = read("coin=BTCUSDT&timeframe=5m");
    const lastAddress = read("coin=ETHUSDT&timeframe=4h");

    expect(findChart(address, list, lastAddress)?.timeframe).toBe("5m");
  });

  it("finds nothing for a coin we don't have", () => {
    expect(findChart(read("coin=NOPE"), list, null)).toBeNull();
  });

  it("opens the last chart when the address names no coin", () => {
    const lastAddress = read("coin=BTCUSDT&timeframe=1d");

    expect(findChart(read(""), list, lastAddress)).toEqual({
      instrument: btc,
      timeframe: "1d",
    });
  });

  it.each([
    ["the first time", null],
    ["when the last coin is gone", read("coin=GONE")],
  ])("opens the first coin %s", (_case, lastAddress) => {
    expect(findChart(read(""), list, lastAddress)?.instrument).toBe(eth);
  });
});

describe("writeAddress", () => {
  const target = {
    instrument: eth,
    timeframe: "1d",
  } as const;

  it("remembers the coin and timeframe", () => {
    writeAddress(target, "same step");

    expect(window.location.search).toBe(
      "?coin=ETHUSDT&market=perp&timeframe=1d",
    );
    expect(loadLastAddress()).toEqual({
      symbol: "ETHUSDT",
      market: "perp",
      timeframe: "1d",
    });
  });

  it("leaves the address of the page Back went to alone", () => {
    window.history.replaceState(null, "", "/home");

    writeAddress({ instrument: instrument(), timeframe: "1h" }, "same step");

    expect(window.location.search).toBe("");
    expect(loadLastAddress()).toBeNull();
  });

  it("adds a step for Back only when asked, and never for the same address", () => {
    const stepCount = window.history.length;

    writeAddress(target, "same step");
    expect(window.history.length).toBe(stepCount);

    writeAddress({ ...target, instrument: btc }, "new step for Back");
    writeAddress({ ...target, instrument: btc }, "new step for Back");
    expect(window.history.length).toBe(stepCount + 1);
  });

  it("still works when the browser refuses to store anything", () => {
    const refuse = () => {
      throw new DOMException("Full", "QuotaExceededError");
    };
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);

    writeAddress(target, "same step");

    expect(window.location.search).toBe(
      "?coin=ETHUSDT&market=perp&timeframe=1d",
    );
    expect(loadLastAddress()).toBeNull();
  });
});
