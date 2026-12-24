import type { ReactNode } from "react";

import { SiteHeader } from "@/components/site-header";

/** What the login and signup pages share: everything around the form. */
export function AuthScreen({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-svh flex-col overflow-x-clip">
      <SiteHeader />
      <main className="relative flex flex-1 flex-col items-center px-3 pt-1.5 pb-15 md:justify-center md:px-5">
        <div className="relative w-full max-w-md rounded-2xl bg-panel shadow-[0_0_0_1px_var(--color-raised),0_24px_80px_#050b14b3]">
          <div className="px-5 pt-5 pb-2.5 md:px-8 md:pt-6.5 md:pb-4.5">
            {children}
          </div>
        </div>
      </main>
    </div>
  );
}
