import { QueryClientProvider } from "@tanstack/react-query";
import { type RenderResult, render } from "@testing-library/react";
import type { ReactElement } from "react";

import { makeQueryClient } from "@/lib/query-client";

/** Render `ui` inside a fresh QueryClient with the app's real defaults, so no cache leaks between tests. */
export function renderWithQueryClient(ui: ReactElement): RenderResult {
  return render(
    <QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>,
  );
}
