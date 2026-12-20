import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiStatus } from "@/components/api-status";

function stubFetch(result: Response | Error): void {
  const fetchMock =
    result instanceof Error
      ? vi.fn().mockRejectedValue(result)
      : vi.fn().mockResolvedValue(result);
  vi.stubGlobal("fetch", fetchMock);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("ApiStatus", () => {
  it("shows ok when the backend answers", async () => {
    stubFetch(new Response(null, { status: 200 }));
    render(<ApiStatus />);
    expect(await screen.findByText("API: ok")).toBeDefined();
  });

  it("shows down when the backend returns an error", async () => {
    stubFetch(new Response(null, { status: 502 }));
    render(<ApiStatus />);
    expect(await screen.findByText("API: down")).toBeDefined();
  });

  it("shows down when the request fails", async () => {
    stubFetch(new TypeError("fetch failed"));
    render(<ApiStatus />);
    expect(await screen.findByText("API: down")).toBeDefined();
  });
});
