import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import WatchlistPage from "@/app/(protected)/watchlist/page";
import { requireUser } from "@/features/auth/current-user";
import type { Role } from "@/lib/api/generated";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

vi.mock("@/features/auth/current-user");
vi.mock("@/features/market-data/api");

afterEach(() => {
  vi.resetAllMocks();
});

it("sends a viewer to Home", async () => {
  logInAs("viewer");

  await expect(WatchlistPage()).rejects.toMatchObject({
    digest: expect.stringMatching(/^NEXT_REDIRECT;.*;\/home;/),
  });
});

it("opens for an admin", async () => {
  logInAs("admin");

  renderWithQueryClient(await WatchlistPage());

  expect(screen.getByRole("heading", { name: "Watchlist" })).toBeTruthy();
});

function logInAs(role: Role): void {
  vi.mocked(requireUser).mockResolvedValue({
    id: 1,
    email: "bob@example.com",
    role,
  });
}
