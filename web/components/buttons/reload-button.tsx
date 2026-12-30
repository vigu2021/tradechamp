"use client";

import { TryAgainButton } from "@/components/buttons/try-again-button";

/** For a failure on the server, which only a new page can try again. */
export function ReloadButton() {
  return <TryAgainButton onClick={() => window.location.reload()} />;
}
