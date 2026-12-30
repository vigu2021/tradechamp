import { screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { HomeScreen } from "@/features/auth/components/home-screen";
import { renderWithQueryClient } from "@/tests/support/render-with-query-client";

it.each([
  { role: "admin" as const, watchlistLinks: 1 },
  { role: "viewer" as const, watchlistLinks: 0 },
])("shows $role $watchlistLinks links to the watchlist", ({
  role,
  watchlistLinks,
}) => {
  renderWithQueryClient(
    <HomeScreen user={{ id: 1, email: "bob@example.com", role }} />,
  );

  expect(screen.queryAllByRole("link", { name: "Watchlist" })).toHaveLength(
    watchlistLinks,
  );
});
