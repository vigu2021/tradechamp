import type { ReactNode } from "react";

import { LogoMark } from "@/components/layout/logo-mark";

/** The bar on top of every page: the logo, which leads to the landing page, and the page's own links if it has any. */
export function SiteHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="relative z-10 flex h-17 flex-none items-center justify-between px-4 min-[22rem]:px-6 md:h-19 md:px-8">
      {/* A plain link, not `<Link>`: see `LoginForm`. */}
      <a
        href="/"
        className="inline-flex min-h-11 items-center gap-2.5 rounded text-lg min-[22rem]:text-xl font-semibold tracking-tight"
      >
        <LogoMark />
        Tradechamp
      </a>
      {children}
    </header>
  );
}
