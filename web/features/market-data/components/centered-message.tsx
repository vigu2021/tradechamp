import type { ReactNode } from "react";

/** Fills the chart's place when there is no chart to show. */
export function CenteredMessage({ children }: { children: ReactNode }) {
  return (
    <div className="absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 bg-page p-6 text-center">
      {children}
    </div>
  );
}

export function TryAgainButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="pointer-events-auto min-h-11 rounded-lg px-3 font-semibold text-accent hover:bg-raised"
    >
      Try again
    </button>
  );
}
