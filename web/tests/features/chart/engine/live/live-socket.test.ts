import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  LiveSocket,
  type PriceChange,
} from "@/features/chart/engine/live/live-socket";
import { candle } from "@/tests/features/chart/builders";
import { FakeBackend } from "@/tests/features/chart/fake-backend";
import { instrument } from "@/tests/support/coins";

const BTC = 5;
const ETH = 7;
const MINUTES = [candle(Date.parse("2026-12-28T12:00Z"), "7")];

let backend: FakeBackend;
let socket: LiveSocket;
let heard: PriceChange["type"][];

const onCoinList = vi.fn();
const onRefused = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  heard = [];
  backend = new FakeBackend();
  backend.coins = [instrument()];
});

afterEach(() => {
  socket.close();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe("following a coin", () => {
  it("waits for the coin list, and then gets its prices", async () => {
    open();
    follow(BTC);
    expect(backend.followed).toEqual([]);

    await settle();
    expect(backend.socket.url).toBe("ws://localhost:3000/api/chart/live");
    expect(onCoinList).toHaveBeenCalledExactlyOnceWith([instrument()]);
    expect(backend.followed).toEqual([BTC]);
    backend.socket.sendMinutes(BTC, MINUTES);
    backend.socket.sendStopped(BTC);

    expect(heard).toEqual(["minutes", "stopped"]);
  });

  it("asks for nothing while no coin is followed", async () => {
    open();

    await settle();

    expect(backend.followed).toEqual([]);
  });

  it("doesn't hear a late message of the coin before", async () => {
    open();
    await settle();
    const stop = follow(BTC);
    stop();
    backend.socket.sendMinutes(BTC, MINUTES);
    follow(ETH);

    backend.socket.sendMinutes(BTC, MINUTES);
    backend.socket.sendStopped(BTC);

    expect(heard).toEqual([]);
    expect(backend.followed).toEqual([BTC, null, ETH]);
  });

  it("goes on with the next coin when the one before is stopped late", async () => {
    open();
    await settle();
    const stop = follow(BTC);
    follow(ETH);

    stop();
    backend.socket.sendMinutes(ETH, MINUTES);

    expect(heard).toEqual(["minutes"]);
    expect(backend.followed).toEqual([BTC, ETH]);
  });

  it("asks again after connecting again", async () => {
    open();
    await settle();
    follow(BTC);

    backend.socket.drop();
    expect(heard).toEqual(["lost"]);
    await vi.advanceTimersByTimeAsync(1000);

    expect(backend.followed).toEqual([BTC, BTC]);
  });

  it("doesn't bring back a coin that was left while not connected", async () => {
    open();
    await settle();
    const stop = follow(BTC);
    backend.socket.drop();

    stop();
    await vi.advanceTimersByTimeAsync(1000);

    expect(backend.sockets).toHaveLength(2);
    expect(backend.followed).toEqual([BTC]);
  });
});

describe("trying again", () => {
  it("waits longer each time, up to 8 seconds, and never stops", async () => {
    open();
    backend.socket.drop();

    for (const waitMs of [1000, 2000, 4000, 8000, 8000, 8000]) {
      const socketCount = backend.sockets.length;
      // Refused at once, each time.
      backend.isUp = false;
      await vi.advanceTimersByTimeAsync(waitMs - 1);
      expect(backend.sockets).toHaveLength(socketCount);
      await vi.advanceTimersByTimeAsync(1);
      expect(backend.sockets).toHaveLength(socketCount + 1);
      backend.socket.drop();
    }
  });

  it("starts over at 1 second once the coin list came", async () => {
    backend.isUp = false;
    open();
    backend.socket.drop();
    await vi.advanceTimersByTimeAsync(1000);
    backend.socket.drop();
    backend.isUp = true;
    await vi.advanceTimersByTimeAsync(2000);
    expect(onCoinList).toHaveBeenCalledOnce();

    backend.socket.drop();
    await vi.advanceTimersByTimeAsync(1000);

    expect(backend.sockets).toHaveLength(4);
  });

  it.each([
    ["the page is shown again", () => showPage()],
    ["the browser is online again", () => goOnline()],
  ])("tries at once when %s, and only once", async (_case, comeBack) => {
    backend.isUp = false;
    open();
    backend.socket.drop();

    comeBack();
    expect(backend.sockets).toHaveLength(2);
    comeBack();
    await vi.advanceTimersByTimeAsync(1500);

    expect(backend.openSockets).toHaveLength(1);
    expect(backend.sockets).toHaveLength(2);
  });

  it("keeps a working connection when the page is shown again", async () => {
    open();
    await settle();

    showPage();

    expect(backend.openSockets).toHaveLength(1);
    expect(backend.sockets).toHaveLength(1);
  });

  it("does nothing when the page is hidden", async () => {
    open();
    backend.socket.drop();
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");

    document.dispatchEvent(new Event("visibilitychange"));

    expect(backend.sockets).toHaveLength(1);
  });
});

describe("a refusal", () => {
  it("is told apart from a connection that is lost", async () => {
    backend.isUp = false;
    open();
    follow(BTC);
    backend.socket.drop();
    expect(onRefused).toHaveBeenCalledTimes(1);
    expect(heard).toEqual([]);

    backend.isUp = true;
    await vi.advanceTimersByTimeAsync(1000);
    backend.socket.drop();

    expect(onRefused).toHaveBeenCalledTimes(1);
    expect(heard).toEqual(["lost"]);
  });

  it("is also a connection that never opens", async () => {
    backend.isUp = false;
    open();
    const { socket: hangingSocket } = backend;

    await vi.advanceTimersByTimeAsync(5000);

    expect(onRefused).toHaveBeenCalledOnce();
    expect(hangingSocket.isClosed).toBe(true);
  });
});

describe("silence", () => {
  it("is fine while the server says it is still connected", async () => {
    open();
    await settle();
    follow(BTC);

    await vi.advanceTimersByTimeAsync(60_000);

    expect(heard).toEqual([]);
    expect(backend.sockets).toHaveLength(1);
  });

  it("isn't a message of a type this page doesn't know", async () => {
    open();
    await settle();
    follow(BTC);
    const { socket } = backend;
    socket.isSilent = true;

    await vi.advanceTimersByTimeAsync(4000);
    socket.sendMessage({ type: "alert_fired" });
    await vi.advanceTimersByTimeAsync(4000);

    expect(heard).toEqual([]);
  });

  it("of 5 seconds is a lost connection, and nothing later counts", async () => {
    open();
    await settle();
    follow(BTC);
    const { socket: silentSocket } = backend;
    silentSocket.isSilent = true;

    await vi.advanceTimersByTimeAsync(4999);
    expect(heard).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    silentSocket.sendMinutes(BTC, MINUTES);

    expect(heard).toEqual(["lost"]);
    expect(silentSocket.isClosed).toBe(true);
  });

  it("during a sleep makes a late message worthless", async () => {
    open();
    await settle();
    follow(BTC);

    sleepFor(60_000);
    backend.socket.sendMinutes(BTC, MINUTES);

    expect(heard).toEqual(["lost"]);
  });

  it("during a sleep is noticed as soon as the page is shown, and it connects at once", async () => {
    open();
    await settle();
    follow(BTC);

    sleepFor(60_000);
    showPage();
    await settle();

    expect(heard).toEqual(["lost"]);
    expect(backend.sockets).toHaveLength(2);
    expect(backend.followed).toEqual([BTC, BTC]);
  });
});

describe("once closed", () => {
  it("hears nothing more, and never connects again", async () => {
    open();
    await settle();
    follow(BTC);
    onCoinList.mockClear();

    socket.close();
    backend.socket.sendMinutes(BTC, MINUTES);
    backend.socket.sendCoins([]);
    backend.socket.drop();
    showPage();
    goOnline();
    await vi.advanceTimersByTimeAsync(60_000);

    expect(backend.openSockets).toEqual([]);
    expect(backend.sockets).toHaveLength(1);
    expect(heard).toEqual([]);
    expect(onCoinList).not.toHaveBeenCalled();
    expect(onRefused).not.toHaveBeenCalled();
  });

  it("stops waiting to try again", async () => {
    open();
    backend.socket.drop();

    socket.close();
    await vi.advanceTimersByTimeAsync(60_000);

    expect(backend.sockets).toHaveLength(1);
  });
});

function open(): void {
  socket = new LiveSocket({ onCoinList, onRefused });
}

function follow(instrumentId: number): () => void {
  return socket.followPrice(instrumentId, ({ type }) => heard.push(type));
}

async function settle(): Promise<void> {
  await vi.advanceTimersByTimeAsync(0);
}

function showPage(): void {
  document.dispatchEvent(new Event("visibilitychange"));
}

function goOnline(): void {
  window.dispatchEvent(new Event("online"));
}

/** The clock goes on, and no timer fires. */
function sleepFor(milliseconds: number): void {
  vi.setSystemTime(Date.now() + milliseconds);
}
