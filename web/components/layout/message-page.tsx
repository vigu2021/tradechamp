import type { ReactNode } from "react";

import { SiteHeader } from "@/components/layout/site-header";

/** A whole page with only a short message, such as "Loading...". */
export function MessagePage({ children }: { children: ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <p>{children}</p>
      </main>
    </>
  );
}
