import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MAX_BINANCE_CANDLES } from "@/features/chart/binance";
import type { LiveCandles } from "@/features/chart/engine/live/live-candles";
import {
  type FeedMemory,
  LiveFeed,
} from "@/features/chart/engine/live/live-feed";
import { MINUTE_MS } from "@/features/chart/timeframes";
import { candle } from "@/tests/features/chart/builders";
import {
  candlesAnswer,
  FakeBinance,
} from "@/tests/features/chart/fake-binance";

const NOW = Date.parse("2026-12-28T12:03:30Z");
const NOON = Date.parse("2026-12-28T12:00Z");

let binance: FakeBinance;
let memory: FeedMemory;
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
  memory = { patienceUntil: null, slowDownUntil: 0 };
  feed = newFeed();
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
    // The answer itself doesn't say when Binance made it.
    expect(knownUntil()).toBe(NOON + MINUTE_MS);
  });

  it("knows how far an answer goes, also without a message", async () => {
    const newest = NOON + 2 * MINUTE_MS;
    binance.answerCandles = async () =>
      candlesAnswer([
        candle(NOON, "100"),
        candle(NOON + MINUTE_MS, "101"),
        candle(newest, "102"),
      ]);

    await connect();

    expect(knownUntil()).toBe(newest);
  });

  it("knows as much when a candle's last message comes after the next one's first", async () => {
    let answer = (_response: Response) => {};
    binance.answerCandles = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    await connect();
    const nextMinute = NOON + MINUTE_MS;
    const { socket } = binance;
    socket.sendCandle(candle(nextMinute, "102"), 1, nextMinute + 500);
    socket.sendCandle(candle(NOON, "101"), 6, nextMinute + 600);

    answer(candlesAnswer([candle(NOON, "100")]));
    await wait(0);

    expect(knownUntil()).toBe(nextMinute + 500);
  });

  it("says it isn't live after 3 seconds, and stays silent until then", async () => {
    binance.isUp = false;
    await connect();
    await wait(2900);
    expect(changes).toEqual([]);

    await wait(200);

    expect(status()).toBe("lost");
  });

  it("says nothing either when it fails sooner and then works", async () => {
    await connectWhileDown();
    binance.socket.drop();
    binance.isUp = true;
    await wait(1000);

    expect(changes.map((live) => live.status)).toEqual(["live"]);
  });

  it.each([
    ["nothing", []],
    ["a later start", [candle(NOON + MINUTE_MS, "102")]],
  ])("asks again after an answer with %s", async (_what, candles) => {
    binance.answerCandles = async () => candlesAnswer(candles);
    await connect();
    expect(binance.openSockets).toHaveLength(0);

    await wait(1000);
    expect(binance.requests).toHaveLength(2);
    await wait(2000);

    expect(changes.map((live) => live.status)).toEqual(["lost"]);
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
    expect(status()).toBeUndefined();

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
  });

  it("knows how far its candles go", async () => {
    await connect();
    const minute = NOON + 3 * MINUTE_MS;

    binance.socket.sendCandle(candle(minute, "101"), 1);
    expect(knownUntil()).toBe(NOW);
    binance.socket.sendCandle(
      candle(minute, "102"),
      2,
      minute + MINUTE_MS + 300,
    );

    // The last message of a candle comes after its end.
    expect(knownUntil()).toBe(minute + MINUTE_MS);
  });

  it("leaves out candles our server has by now", async () => {
    await connect();
    binance.socket.sendCandle(candle(NOON + MINUTE_MS, "101"), 1);
    newestSavedMinute = NOON + 2 * MINUTE_MS;

    binance.socket.sendCandle(candle(NOON + 2 * MINUTE_MS, "102"), 1);
    // The chart can go back to what was saved earlier.
    newestSavedMinute = NOON;
    binance.socket.sendCandle(candle(NOON + 2 * MINUTE_MS, "103"), 2);

    expect(closes()).toEqual([103]);
    expect(changes.at(-1)?.coveredFrom).toBe(NOON + 2 * MINUTE_MS);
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

  it("asks again itself when the device slept and nobody said so", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    vi.setSystemTime(NOW + 60 * MINUTE_MS);

    await wait(10_000);

    expect(status()).toBe("connecting");
    expect(binance.socket.heartbeatCount).toBe(1);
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

  it("makes the next feed wait too", async () => {
    binance.answerCandles = async () => new Response("", { status: 418 });
    await connect();
    feed.close();

    feed = newFeed();
    await connect();
    await wait(59_000);
    expect(binance.sockets).toHaveLength(1);
    await wait(1000);

    expect(binance.sockets).toHaveLength(2);
  });

  it("tries at once when the page is shown again", async () => {
    await connect();
    binance.socket.drop();

    document.dispatchEvent(new Event("visibilitychange"));
    await wait(0);

    expect(status()).toBe("live");
  });

  it("waits only a second again once the page is shown, however often it failed", async () => {
    await connect();
    const tooManyCandles = Array.from(
      { length: MAX_BINANCE_CANDLES },
      (_, index) => candle(NOON + index * MINUTE_MS, "101"),
    );
    binance.answerCandles = async () => candlesAnswer(tooManyCandles);
    binance.socket.drop();
    await wait(120_000);

    document.dispatchEvent(new Event("visibilitychange"));
    await wait(0);
    expect(status()).toBe("lost");
    binance.answerCandles = async () => candlesAnswer([candle(NOON, "100")]);
    await wait(1000);

    expect(status()).toBe("live");
  });

  it("still knows how far its candles go, also without a new message", async () => {
    await connect();
    binance.socket.sendCandle(candle(NOON + 3 * MINUTE_MS, "101"), 1);
    binance.socket.drop();

    await wait(1000);

    expect(status()).toBe("live");
    expect(knownUntil()).toBe(NOW);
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

  it("doesn't trust the answer to a heartbeat from before", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    await wait(10_000);
    vi.setSystemTime(NOW + 60 * MINUTE_MS);

    binance.socket.answerHeartbeat(1);

    expect(status()).toBe("lost");
  });

  it("doesn't trust candles it asked for before", async () => {
    let answer = (_response: Response) => {};
    binance.answerCandles = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    await connect();
    vi.setSystemTime(NOW + 60 * MINUTE_MS);

    answer(candlesAnswer([candle(NOON, "100")]));
    await wait(0);

    expect(changes).toEqual([]);
    expect(binance.openSockets).toHaveLength(0);
  });

  it("only counts the answer to the newest heartbeat", async () => {
    await connect();
    binance.socket.answersHeartbeats = false;
    await wait(10_000);
    binance.socket.answerHeartbeat(1);
    sleepAndWake();

    binance.socket.answerHeartbeat(1);

    expect(status()).toBe("connecting");
  });

  it("connects again when no answer comes", async () => {
    await connect();
    // Longer than the patience it started with.
    await wait(4000);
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

describe("once closed", () => {
  it("says nothing more, and never connects again", async () => {
    await connect();
    const { socket } = binance;
    feed.close();

    socket.sendCandle(candle(NOON, "101"), 6);
    socket.drop();
    window.dispatchEvent(new Event("offline"));
    await wait(120_000);

    expect(changes).toHaveLength(1);
    expect(binance.sockets).toHaveLength(1);
  });

  it("ignores an answer still on its way", async () => {
    let answer = (_response: Response) => {};
    binance.answerCandles = () =>
      new Promise((resolve) => {
        answer = resolve;
      });
    await connect();
    feed.close();

    answer(candlesAnswer([candle(NOON, "100")]));
    await wait(10_000);

    expect(changes).toEqual([]);
  });

  it("stops waiting to try again", async () => {
    await connect();
    binance.socket.drop();

    feed.close();
    await wait(60_000);

    expect(binance.sockets).toHaveLength(1);
  });
});

/** Another feed takes over within the 3 seconds, as after quick switches of timeframe. */
it("doesn't get 3 new seconds from every new feed", async () => {
  binance.isUp = false;
  await connect();
  await wait(2000);
  feed.close();

  feed = newFeed();
  await connect();
  await wait(1100);

  expect(status()).toBe("lost");
});

it("gives the next feed 3 seconds after being live, however long that took", async () => {
  await connectWhileDown();
  await wait(1500);
  binance.socket.drop();
  binance.isUp = true;
  await wait(1000);
  expect(status()).toBe("live");
  feed.close();
  changes = [];
  binance.isUp = false;

  feed = newFeed();
  await connect();
  await wait(2900);

  expect(changes).toEqual([]);
});

function newFeed(): LiveFeed {
  return new LiveFeed(
    {
      symbol: "BTCUSDT",
      timeframe: "1m",
      newestSavedMinute: () => newestSavedMinute,
    },
    memory,
    (live) => changes.push(live),
  );
}

async function connect(): Promise<void> {
  feed.connect();
  await wait(0);
}

async function connectWhileDown(): Promise<void> {
  binance.isUp = false;
  await connect();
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

const knownUntil = () => changes.at(-1)?.knownUntil;
