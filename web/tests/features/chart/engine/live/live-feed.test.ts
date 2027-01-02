import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { LiveMinutes } from "@/features/chart/engine/live/live-candles";
import { LiveFeed } from "@/features/chart/engine/live/live-feed";
import { LiveSocket } from "@/features/chart/engine/live/live-socket";
import { candle } from "@/tests/features/chart/builders";
import { FakeBackend } from "@/tests/features/chart/fake-backend";

const BTC = 5;
const MINUTES = [candle(Date.parse("2026-12-28T12:00Z"), "7")];

let backend: FakeBackend;
let socket: LiveSocket;
let feed: LiveFeed;
let heard: LiveMinutes[];

beforeEach(async () => {
  vi.useFakeTimers();
  backend = new FakeBackend();
  socket = new LiveSocket({ onCoinList: () => {}, onRefused: () => {} });
  await vi.advanceTimersByTimeAsync(0);
  heard = [];
  feed = new LiveFeed(socket, BTC, (live) => heard.push(live));
});

afterEach(() => {
  feed.close();
  socket.close();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("is live from the first price on, and no longer once it stops", () => {
  feed.connect();
  backend.socket.sendMinutes(BTC, MINUTES);
  backend.socket.sendStopped(BTC);
  backend.socket.sendMinutes(BTC, MINUTES);
  backend.socket.drop();

  expect(heard).toEqual([
    { status: "live", minutes: MINUTES },
    { status: "lost", minutes: MINUTES },
    { status: "live", minutes: MINUTES },
    { status: "lost", minutes: MINUTES },
  ]);
});

it("says it isn't live after 3 seconds without a price, and nothing until then", async () => {
  feed.connect();
  await vi.advanceTimersByTimeAsync(2900);
  expect(heard).toEqual([]);

  await vi.advanceTimersByTimeAsync(200);

  expect(heard).toEqual([{ status: "lost", minutes: [] }]);
});

it("doesn't say so once it was live", async () => {
  feed.connect();
  backend.socket.sendMinutes(BTC, MINUTES);

  await vi.advanceTimersByTimeAsync(4000);

  expect(heard.map(({ status }) => status)).toEqual(["live"]);
});

it("asks for its coin once, and only when told to connect", () => {
  expect(backend.followed).toEqual([]);

  feed.connect();
  feed.connect();

  expect(backend.followed).toEqual([BTC]);
});

it("says nothing more once closed", async () => {
  feed.connect();
  feed.close();

  backend.socket.sendMinutes(BTC, MINUTES);
  await vi.advanceTimersByTimeAsync(4000);

  expect(heard).toEqual([]);
  expect(backend.followed).toEqual([BTC, null]);
});
