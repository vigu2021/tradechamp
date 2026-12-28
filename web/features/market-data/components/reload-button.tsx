"use client";

import { TryAgainButton } from "@/features/market-data/components/centered-message";

/** For a failure on the server, which only a new page can try again. */
export function ReloadButton() {
  return <TryAgainButton onClick={() => window.location.reload()} />;
}
