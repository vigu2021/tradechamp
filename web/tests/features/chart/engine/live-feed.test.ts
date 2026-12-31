import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MAX_BINANCE_CANDLES } from "@/features/chart/binance";
import type { LiveCandles } from "@/features/chart/engine/live-candles";
import { LiveFeed } from "@/features/chart/engine/live-feed";
import { MINUTE_MS } from "@/features/chart/timeframes";
import { candle } from "@/tests/features/chart/builders";
import {
  candlesAnswer,
  FakeBinance,
} from "@/tests/features/chart/fake-binance";

const NOW = Date.parse("2026-12-28T12:03:30Z");
const NOON = Date.parse("2026-12-28T12:00Z");

let binance: FakeBinance;
let feed: LiveFeed;
let changes: LiveCandles[];
let newestSavedMinute: number;

beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
  binance = new FakeBinance();
  binance.isUp = true;
  binance.answerCandles = async () => candlesAnswer([candle(NOON, "100")], 5);
  changes = [];
  newestSavedMinute = NOON;
  feed = new LiveFeed(
    {
      symbol: "BTCUSDT",
      timeframe: "1m",
      newestSavedMinute: () => newestSavedMinute,
    },
    (live) => changes.push(live),
  );
});

afterEach(() => {
  feed.close();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("connecting", () => {
  it("isn't live before the candles it missed are there", async () => {
    let answer = (_response: Response) => {};
    binance.answerCandles = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    await connect();
    binance.socket.sendCandle(candle(NOON + MINUTE_MS, "102"), 1);
    expect(changes).toEqual([]);

    answer(candlesAnswer([candle(NOON, "100")]));
    await wait(0);

    expect(changes).toHaveLength(1);
    expect(status()).toBe("live");
    expect(closes()).toEqual([100, 102]);
  });

  it("keeps a held message only if it has more trades than the answer", async () => {
    let answer = (_response: Response) => {};
    binance.answerCandles = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    await connect();
    binance.socket.sendCandle(candle(NOON, "99"), 4);

    answer(candlesAnswer([candle(NOON, "100")], 5));
    await wait(0);

    expect(closes()).toEqual([100]);
  });

  it("says it isn't live after 3 seconds, and stays silent until then", async () => {
    binance.isUp = false;
    await connect();
    await wait(2900);
    expect(changes).toEqual([]);

    await wait(200);

    expect(status()).toBe("lost");
  });

  it("gives up on a socket that never opens, and tries again", async () => {
    binance.isUp = false;
    await connect();

    await wait(10_000);
    expect(binance.openSockets).toHaveLength(0);
    await wait(1000);

    expect(binance.sockets).toHaveLength(2);
  });

  it("gives up on a request that hangs, and cancels it", async () => {
    binance.answerCandles = () => new Promise(() => {});
    await connect();

    await wait(10_000);

    expect(status()).toBe("lost");
    expect(binance.requests[0]?.signal.aborted).toBe(true);
  });

  it("asks again from the newer saved minute when it is too far behind", async () => {
    const tooMany = Array.from({ length: MAX_BINANCE_CANDLES }, (_empty, i) =>
      candle(NOON + i * MINUTE_MS),
    );
    binance.answerCandles = async () => candlesAnswer(tooMany);
    await connect();
    expect(status()).toBe("lost");

    newestSavedMinute = NOON + 2 * MINUTE_MS;
    binance.answerCandles = async () =>
      candlesAnswer([candle(newestSavedMinute, "103")]);
    await wait(1000);

    expect(binance.requests[1]?.url.searchParams.get("startTime")).toBe(
      String(newestSavedMinute),
    );
    expect(status()).toBe("live");
    expect(closes()).toEqual([103]);
  });
});

describe("while live", () => {
  it("changes the newest candle, and starts the next one", async () => {
    await connect();

    binance.socket.sendCandle(candle(NOON, "101"), 6);
    expect(closes()).toEqual([101]);
    binance.socket.sendCandle(candle(NOON + MINUTE_MS, "102"), 1);

    expect(closes()).toEqual([101, 102]);
    expect(changes.at(-1)?.knownUntil).toBe(NOW);
  });

  it("stays live while a quiet coin only answers heartbeats", async () => {
    await connect();

    await wait(60_000);

    expect(status()).toBe("live");
    expect(binance.sockets).toHaveLength(1);
    expect(binance.socket.heartbeatCount).toBeGreaterThan(4);
  });

  it("is lost 5 seconds after a heartbeat nobody answers", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;

    await wait(14_900);
    expect(status()).toBe("live");
    await wait(200);

    expect(status()).toBe("lost");
    expect(binance.openSockets).toHaveLength(0);
  });

  it.each([
    ["the socket closes", () => binance.socket.drop()],
    [
      "the browser goes offline",
      () => window.dispatchEvent(new Event("offline")),
    ],
    ["Binance sends something else", () => binance.socket.sendText("{}")],
  ])("is lost at once when %s", async (_what, lose) => {
    await connect();

    lose();

    expect(status()).toBe("lost");
    expect(closes()).toEqual([100]);
  });
});

describe("after losing the connection", () => {
  it("waits longer each time, and starts over once it was live", async () => {
    await connect();
    binance.isUp = false;
    binance.socket.drop();
    await wait(1000);
    expect(binance.sockets).toHaveLength(2);

    binance.socket.drop();
    await wait(1900);
    expect(binance.sockets).toHaveLength(2);
    binance.isUp = true;
    await wait(100);
    expect(status()).toBe("live");

    binance.socket.drop();
    await wait(1000);

    expect(binance.sockets).toHaveLength(4);
  });

  it("waits a minute when Binance says to slow down, also after coming back online", async () => {
    binance.answerCandles = async () => new Response("", { status: 429 });
    await connect();
    window.dispatchEvent(new Event("offline"));
    window.dispatchEvent(new Event("online"));
    await wait(59_000);
    expect(binance.sockets).toHaveLength(1);

    await wait(1000);

    expect(binance.sockets).toHaveLength(2);
  });

  it("tries at once when the browser is online again", async () => {
    await connect();
    window.dispatchEvent(new Event("offline"));

    window.dispatchEvent(new Event("online"));
    await wait(0);

    expect(status()).toBe("live");
  });
});

describe("after the device slept", () => {
  it("isn't live until a heartbeat is answered", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    sleepAndWake();
    expect(status()).toBe("connecting");

    // Sent before it slept, so it says nothing about now.
    binance.socket.sendCandle(candle(NOON, "101"), 6, NOW);
    expect(status()).toBe("connecting");
    binance.socket.answerHeartbeat(binance.socket.heartbeatCount);

    expect(status()).toBe("live");
  });

  it("isn't live when a late message comes before the wake-up", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    vi.setSystemTime(NOW + 60 * MINUTE_MS);
    binance.socket.sendCandle(candle(NOON, "101"), 6, NOW);

    document.dispatchEvent(new Event("visibilitychange"));

    expect(status()).toBe("connecting");
  });

  it("connects again when no answer comes", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    sleepAndWake();

    await wait(3000);
    expect(status()).toBe("lost");
    await wait(3000);

    expect(binance.sockets).toHaveLength(2);
    expect(status()).toBe("live");
  });

  it("stays live after a short look at another tab", async () => {
    await connect();

    document.dispatchEvent(new Event("visibilitychange"));

    expect(changes).toHaveLength(1);
  });
});

it("says nothing after it is closed, and never connects again", async () => {
  await connect();
  const { socket } = binance;
  feed.close();
  const changeCount = changes.length;

  socket.sendCandle(candle(NOON, "101"), 6);
  socket.drop();
  window.dispatchEvent(new Event("offline"));
  await wait(120_000);

  expect(changes).toHaveLength(changeCount);
  expect(binance.sockets).toHaveLength(1);
});

async function connect(): Promise<void> {
  feed.connect();
  await wait(0);
}

async function wait(milliseconds: number): Promise<void> {
  await vi.advanceTimersByTimeAsync(milliseconds);
}

/** The clock went on, and no timer ran. */
function sleepAndWake(): void {
  vi.setSystemTime(NOW + 60 * MINUTE_MS);
  document.dispatchEvent(new Event("visibilitychange"));
}

const status = () => changes.at(-1)?.status;

const closes = () => changes.at(-1)?.candles.map(({ close }) => close);
