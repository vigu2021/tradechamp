"use client";

import { type ReactNode, useRef } from "react";

import { CANDLES_WHILE_OPEN } from "@/components/example-signal/candles";
import { ExampleCaption } from "@/components/example-signal/example-caption";
import { ExampleChart } from "@/components/example-signal/example-chart";
import { ENDS_AT, momentAt } from "@/components/example-signal/timeline";
import { useExampleClock } from "@/components/example-signal/use-example-clock";
import { SiteHeader } from "@/components/layout/site-header";

/**
 * What the login and signup pages share: the form and, on wide screens, a panel of the same width next to it with
 * what Tradechamp is about.
 */
export function AuthScreen({ children }: { children: ReactNode }) {
  const panelRef = useRef<HTMLElement>(null);
  const clock = useExampleClock({ oncePerTab: true, panelRef });
  const moment = momentAt(clock, CANDLES_WHILE_OPEN);
  const glowFade = clock < ENDS_AT ? "transition-opacity duration-[1.4s]" : "";

  return (
    <div className="relative flex min-h-svh flex-col wide:flex-row">
      <div className="wide:absolute wide:inset-x-0 wide:top-0">
        <SiteHeader />
      </div>

      <section
        ref={panelRef}
        className="hidden w-1/2 flex-col justify-center border-r border-line bg-panel pt-19 wide:flex"
      >
        <div className="px-8">
          <p className="text-2xl font-medium tracking-tight">
            Better trades start with a plan.
          </p>
          <p className="mt-1.5 text-soft">
            Every signal comes with an entry, a stop and a target.
          </p>
        </div>
        <div
          aria-hidden="true"
          className="relative mx-8 mt-6 mb-5 h-[45svh] max-h-110"
        >
          <div
            className={`absolute top-0 right-0 h-3/4 w-2/5 bg-[radial-gradient(closest-side,var(--color-glow),transparent)] ${glowFade} ${moment.status === "watching" ? "opacity-0" : ""}`}
          />
          <ExampleChart
            moment={moment}
            candlesAfterCount={CANDLES_WHILE_OPEN.length}
            place="form"
          />
        </div>
        <ExampleCaption moment={moment} />
      </section>

      <main className="flex flex-1 flex-col items-center px-6 pt-4 pb-15 md:justify-center wide:py-19">
        <div className="w-full max-w-100">{children}</div>
      </main>
    </div>
  );
}
