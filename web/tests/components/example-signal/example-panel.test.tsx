import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ExamplePanel } from "@/components/example-signal/example-panel";

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  Object.defineProperty(document, "fonts", {
    configurable: true,
    value: { ready: Promise.resolve() },
  });
  vi.spyOn(HTMLCanvasElement.prototype, "clientWidth", "get").mockReturnValue(
    800,
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "fonts");
});

describe("ExamplePanel", () => {
  it("still says how the trade ended in a browser that can't draw", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);

    await act(async () => render(<ExamplePanel />));

    expect(screen.getByText("Target hit, +2R")).toBeDefined();
    expect(screen.getByRole("img").getAttribute("aria-label")).toContain(
      "a stop at 88,800 and a target at 92,400",
    );
  });
});
