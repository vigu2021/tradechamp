import { vi } from "vitest";

const FRAMES_MS = 50;

export type Screen = {
  container: HTMLElement;
  resizeTo: (width: number, height?: number) => Promise<void>;
};

/** What the real `lightweight-charts` needs to run without a browser: somewhere to draw, and a size. */
export function openScreen(): Screen {
  const observers: ((width: number, height: number) => void)[] = [];
  vi.useFakeTimers({
    toFake: [
      "requestAnimationFrame",
      "cancelAnimationFrame",
      "setTimeout",
      "clearTimeout",
      "performance",
    ],
  });
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
    drawingNothing(),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly report: (entries: unknown[]) => void) {}
      observe(target: Element) {
        if (target === container) {
          observers.push((width, height) =>
            this.report([{ contentRect: { width, height }, target }]),
          );
        }
      }
      unobserve() {}
      disconnect() {}
    },
  );

  const container = document.createElement("div");
  document.body.append(container);
  for (const name of [
    "page",
    "soft",
    "target",
    "stop",
    "edge",
    "raised",
    "panel",
    "line",
  ]) {
    container.style.setProperty(`--color-${name}`, "#112233");
  }
  return {
    container,
    resizeTo: async (width, height = 600) => {
      for (const report of observers) {
        report(width, height);
      }
      await nextFrames();
    },
  };
}

export function closeScreen({ container }: Screen): void {
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
}

export async function nextFrames(): Promise<void> {
  await vi.advanceTimersByTimeAsync(FRAMES_MS);
}

/** Accepts every drawing call and does nothing. Longer texts are wider, as in a browser. */
function drawingNothing() {
  const context: CanvasRenderingContext2D = new Proxy(
    {} as CanvasRenderingContext2D,
    {
      get: (_context, name) =>
        name === "measureText"
          ? (text: string) => ({
              width: 7 * text.length,
              actualBoundingBoxAscent: 5,
              actualBoundingBoxDescent: 5,
            })
          : () => context,
      set: () => true,
    },
  );
  return context;
}
