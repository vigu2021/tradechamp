import { onlineManager } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, type Mock, vi } from "vitest";

import { ApiStatus } from "@/features/health/components/api-status";
import type { HealthReport } from "@/lib/api/generated";
import { renderWithQueryClient } from "@/tests/render-with-query-client";

const HEALTHY: HealthReport = { status: "ok", postgres: "ok", valkey: "ok" };
const DEGRADED: HealthReport = {
  status: "degraded",
  postgres: "down",
  valkey: "ok",
};

afterEach(() => {
  vi.unstubAllGlobals();
  onlineManager.setOnline(true);
});

describe("ApiStatus", () => {
  it("shows checking, then ok when the backend is healthy", async () => {
    stubFetch().mockResolvedValue(Response.json(HEALTHY));

    renderWithQueryClient(<ApiStatus />);

    expect(screen.getByText("API: checking...")).toBeDefined();
    expect(await screen.findByText("API: ok")).toBeDefined();
  });

  it("shows down at once, without a retry, when the API can't be reached", async () => {
    const fetchMock = stubFetch().mockRejectedValue(
      new TypeError("fetch failed"),
    );

    renderWithQueryClient(<ApiStatus />);

    expect(await screen.findByText("API: down")).toBeDefined();
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("shows down at once, without a retry, when the backend reports itself degraded", async () => {
    const fetchMock = stubFetch().mockResolvedValue(
      Response.json(DEGRADED, { status: 503 }),
    );

    renderWithQueryClient(<ApiStatus />);

    expect(await screen.findByText("API: down")).toBeDefined();
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("still asks, and shows down, when the browser thinks it's offline", async () => {
    onlineManager.setOnline(false);
    const fetchMock = stubFetch().mockRejectedValue(
      new TypeError("fetch failed"),
    );

    renderWithQueryClient(<ApiStatus />);

    expect(await screen.findByText("API: down")).toBeDefined();
    expect(fetchMock).toHaveBeenCalledOnce();
  });
});

function stubFetch(): Mock<typeof fetch> {
  const fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
