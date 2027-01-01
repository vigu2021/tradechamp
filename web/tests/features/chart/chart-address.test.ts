import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  addressText,
  findChart,
  lastChartAddress,
  readAddress,
  writeAddress,
} from "@/features/chart/chart-address";
import { instrument } from "@/tests/support/coins";

const btc = instrument();
const eth = instrument({ id: 3, symbol: "ETHUSDT", baseAsset: "ETH" });
const FROM = Date.parse("2024-08-05T00:00Z");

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
    const text = addressText(btc, "4h", FROM);

    expect(text).toBe(
      "?coin=BTCUSDT&market=perp&timeframe=4h&from=2024-08-05T00:00Z",
    );
    expect(read(text)).toEqual({
      symbol: "BTCUSDT",
      market: "perp",
      timeframe: "4h",
      leftEdgeTime: FROM,
    });
  });

  it("falls back for each part it can't read", () => {
    expect(read("coin=btcusdt&market=x&timeframe=2h&from=soon")).toEqual({
      symbol: "BTCUSDT",
      market: "perp",
      timeframe: null,
      leftEdgeTime: null,
    });
  });

  it("drops seconds, which it never writes", () => {
    expect(read("from=2024-08-05T00:00:42Z").leftEdgeTime).toBe(FROM);
  });
});

describe("findChart", () => {
  const list = [eth, btc];

  it("opens the coin in the address, on 1h if it names no timeframe", () => {
    expect(
      findChart(read("coin=BTCUSDT&market=perp"), list, null, null),
    ).toEqual({ instrument: btc, timeframe: "1h", leftEdgeTime: null });
  });

  it("opens the coin in the address on the last chart's timeframe if it names none", () => {
    const lastAddress = read("coin=ETHUSDT&timeframe=4h");

    expect(findChart(read("coin=BTCUSDT"), list, lastAddress, null)).toEqual({
      instrument: btc,
      timeframe: "4h",
      leftEdgeTime: null,
    });
  });

  it("opens the timeframe in the address, whatever the last chart's was", () => {
    const address = read("coin=BTCUSDT&timeframe=5m");
    const lastAddress = read("coin=ETHUSDT&timeframe=4h");

    expect(findChart(address, list, lastAddress, null)?.timeframe).toBe("5m");
  });

  it("finds nothing for a coin we don't have", () => {
    expect(findChart(read("coin=NOPE"), list, null, null)).toBeNull();
  });

  it("keeps a coin open that was removed meanwhile", () => {
    const target = findChart(read("coin=BTCUSDT"), [eth], null, btc);

    expect(target?.instrument).toBe(btc);
  });

  it("opens the last chart when the address names no coin", () => {
    const lastAddress = read("coin=BTCUSDT&timeframe=1d");

    expect(findChart(read(""), list, lastAddress, null)).toEqual({
      instrument: btc,
      timeframe: "1d",
      leftEdgeTime: null,
    });
  });

  it.each([
    ["the first time", null],
    ["when the last coin is gone", read("coin=GONE")],
  ])("opens the first coin %s", (_case, lastAddress) => {
    expect(findChart(read(""), list, lastAddress, null)?.instrument).toBe(eth);
  });
});

describe("writeAddress", () => {
  const target = {
    instrument: eth,
    timeframe: "1d",
    leftEdgeTime: FROM,
  } as const;

  it("remembers the coin and timeframe, but not the place", () => {
    writeAddress(target, "same step");

    expect(window.location.search).toBe(addressText(eth, "1d", FROM));
    expect(lastChartAddress()).toEqual({
      symbol: "ETHUSDT",
      market: "perp",
      timeframe: "1d",
      leftEdgeTime: null,
    });
  });

  it("leaves the address of the page Back went to alone", () => {
    window.history.replaceState(null, "", "/home");

    writeAddress(
      { instrument: instrument(), timeframe: "1h", leftEdgeTime: null },
      "same step",
    );

    expect(window.location.search).toBe("");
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

    expect(window.location.search).toBe(addressText(eth, "1d", FROM));
    expect(lastChartAddress()).toBeNull();
  });
});
