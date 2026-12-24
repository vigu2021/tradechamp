"use client";

import type { ReactNode } from "react";

import { CANDLES_WHILE_OPEN } from "@/components/example-signal/candles";
import { ExampleChart } from "@/components/example-signal/example-chart";
import { ExampleTicket } from "@/components/example-signal/example-ticket";
import { ENDS_AT, momentAt } from "@/components/example-signal/timeline";
import { useExampleClock } from "@/components/example-signal/use-example-clock";
import { SiteHeader } from "@/components/layout/site-header";

/**
 * What the login and signup pages share: a card with the example's ticket and the form, next to the example graph.
 * On smaller screens the graph is a faint background behind the card.
 */
export function AuthScreen({ children }: { children: ReactNode }) {
  const clock = useExampleClock({ oncePerTab: true });
  const moment = momentAt(clock, CANDLES_WHILE_OPEN);
  const isOpen = moment.status !== "watching";
  const isPlaying = clock < ENDS_AT;

  return (
    <div className="flex min-h-svh flex-col overflow-x-clip [--card-right:max(4.5rem,calc(50vw-38rem))]">
      <SiteHeader />
      <main className="relative flex flex-1 flex-col items-center px-3 pt-1.5 pb-15 md:justify-center md:px-5 wide:items-end wide:px-(--card-right) wide:pt-0 wide:pb-10 wide:[@media(max-height:47.5rem)]:-mt-15 wide:[@media(max-height:47.5rem)]:pb-0">
        <div
          aria-hidden="true"
          className="absolute inset-0 opacity-40 wide:right-[calc(var(--card-right)+28.5rem)] wide:opacity-100"
        >
          <div
            className={`absolute -top-19 -right-50 bottom-0 left-1/5 hidden bg-[radial-gradient(closest-side_at_72%_34%,var(--color-glow),transparent)] wide:block ${isPlaying ? "transition-opacity duration-[1.4s]" : ""} ${isOpen ? "" : "opacity-0"}`}
          />
          <ExampleChart
            moment={moment}
            candlesAfterCount={CANDLES_WHILE_OPEN.length}
            place="form"
          />
        </div>

        <div className="relative w-full max-w-md rounded-2xl bg-panel shadow-[0_0_0_1px_var(--color-raised),0_24px_80px_#050b14b3] wide:max-w-114">
          <ExampleTicket moment={moment} />
          <div className="px-5 pt-5 pb-2.5 md:px-8 md:pt-6.5 md:pb-4.5">
            {children}
          </div>
          {isOpen && isPlaying && (
            <div className="pointer-events-none absolute inset-0 hidden animate-light-up rounded-2xl ring-[1.5px] ring-accent wide:block" />
          )}
        </div>

        <p
          aria-hidden="true"
          className="absolute bottom-4.5 left-6 text-sm text-soft sm:text-[0.9375rem] md:left-gutter wide:bottom-5.5"
        >
          Example data
          <span className="hidden wide:inline">, BTC/USDT on 1h candles</span>
        </p>
      </main>
    </div>
  );
}
