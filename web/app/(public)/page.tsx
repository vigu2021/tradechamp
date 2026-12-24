import { Suspense } from "react";

import { ExamplePanel } from "@/components/example-signal/example-panel";
import { SiteHeader } from "@/components/layout/site-header";
import { AccountLinks } from "@/features/auth/components/account-links";

export default function LandingPage() {
  return (
    <div className="flex min-h-svh flex-col overflow-x-clip">
      <SiteHeader>
        <nav
          aria-label="Account"
          className="flex items-center gap-0.5 font-medium whitespace-nowrap sm:gap-2"
        >
          <Suspense>
            <AccountLinks />
          </Suspense>
        </nav>
      </SiteHeader>
      <main className="relative flex flex-1 flex-col">
        <h1 className="px-6 pt-4 pb-2 text-[clamp(2.25rem,10.6vw,3.75rem)] leading-[1.08] font-[520] tracking-[-0.03em] text-balance md:absolute md:top-[clamp(1.25rem,6vh,4rem)] md:left-8 md:z-10 md:max-w-[9.5em] md:p-0 md:text-[clamp(2.625rem,5.4vw,4.75rem)]">
          Algo signals that come with a way out.
        </h1>
        <ExamplePanel />
      </main>
    </div>
  );
}
