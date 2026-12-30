import type { ReactNode } from "react";

/** Fills the chart's place when there is no chart to show. */
export function CenteredMessage({ children }: { children: ReactNode }) {
  return (
    <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-page p-6 text-center">
      {children}
    </div>
  );
}
