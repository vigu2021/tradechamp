import { act, renderHook } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ENDS_AT } from "@/components/example-signal/timeline";
import { useExampleClock } from "@/components/example-signal/use-example-clock";

const FRAME_MS = 20;

/** The browser's waiting `requestAnimationFrame` calls, by ID. */
const frames = new Map<number, FrameRequestCallback>();
let now = 0;
let lastFrameId = 0;

beforeEach(() => {
  stubReducedMotion(false);
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
    lastFrameId += 1;
    frames.set(lastFrameId, callback);
    return lastFrameId;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => frames.delete(id));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  frames.clear();
  sessionStorage.clear();
});

describe("useExampleClock", () => {
  it("plays to the end, then asks for no more frames", () => {
    const { result } = renderClock();
    expect(result.current).toBe(0);

    playFor(1);
    expect(result.current).toBeCloseTo(1, 1);

    playFor(ENDS_AT);
    expect(result.current).toBe(ENDS_AT);
    expect(frames.size).toBe(0);
  });

  it("is at the end from the start for visitors who want less motion", () => {
    stubReducedMotion(true);

    expect(renderClock().result.current).toBe(ENDS_AT);
    expect(frames.size).toBe(0);
  });

  it("doesn't play in a hidden panel, and still plays once it's visible", () => {
    const { result, unmount } = renderClock({
      oncePerTab: true,
      panelWidth: 0,
    });
    expect(result.current).toBe(ENDS_AT);
    expect(frames.size).toBe(0);
    unmount();

    expect(renderClock({ oncePerTab: true }).result.current).toBe(0);
  });

  it("doesn't play twice in a tab, even when left halfway", () => {
    const { unmount } = renderClock({ oncePerTab: true });
    playFor(1);
    unmount();
    expect(frames.size).toBe(0);

    expect(renderClock({ oncePerTab: true }).result.current).toBe(ENDS_AT);
  });

  it("still plays on the first form after the landing page has played", () => {
    const { unmount } = renderClock({ oncePerTab: false });
    playFor(1);
    unmount();

    expect(renderClock({ oncePerTab: true }).result.current).toBe(0);
  });

  it("plays every time without `oncePerTab`", () => {
    const { unmount } = renderClock();
    playFor(ENDS_AT + 1);
    unmount();

    expect(renderClock().result.current).toBe(0);
  });

  it("plays when React runs its effects twice, as it does in development", () => {
    const { result } = renderClock({ oncePerTab: true, wrapper: StrictMode });

    expect(result.current).toBe(0);
    expect(frames.size).toBe(1);
  });

  it("plays when the browser refuses storage", () => {
    const refuse = () => {
      throw new DOMException("Refused", "SecurityError");
    };
    vi.stubGlobal("sessionStorage", { getItem: refuse, setItem: refuse });

    const { result } = renderClock({ oncePerTab: true });
    playFor(1);

    expect(result.current).toBeCloseTo(1, 1);
    vi.unstubAllGlobals();
  });

  it("carries on where it was after the tab was hidden", () => {
    const { result } = renderClock();
    playFor(1);

    now += 60_000;
    playFor(FRAME_MS / 1000);

    expect(result.current).toBeLessThan(1.2);
  });
});

function renderClock({
  oncePerTab = false,
  panelWidth = 600,
  wrapper,
}: {
  oncePerTab?: boolean;
  panelWidth?: number;
  wrapper?: typeof StrictMode;
} = {}) {
  const panel = document.createElement("div");
  vi.spyOn(panel, "clientWidth", "get").mockReturnValue(panelWidth);
  const panelRef = { current: panel };
  return renderHook(() => useExampleClock({ oncePerTab, panelRef }), {
    wrapper,
  });
}

function playFor(seconds: number) {
  act(() => {
    for (let played = 0; played <= seconds * 1000; played += FRAME_MS) {
      now += FRAME_MS;
      const waiting = [...frames.values()];
      frames.clear();
      for (const callback of waiting) {
        callback(now);
      }
    }
  });
}

function stubReducedMotion(matches: boolean) {
  vi.stubGlobal("matchMedia", () => ({ matches }));
}
