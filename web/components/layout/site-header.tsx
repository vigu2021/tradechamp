import type { ReactNode } from "react";

/** The bar on top of every page: the logo, which leads to the landing page, and the page's own links if it has any. */
export function SiteHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="relative z-10 flex h-17 flex-none items-center justify-between px-4 min-[22rem]:px-6 md:h-19 md:px-8">
      {/* A plain link, not `<Link>`: Next.js would keep a login form alive in the background. */}
      <a
        href="/"
        className="inline-flex min-h-11 items-center gap-2.5 rounded text-lg min-[22rem]:text-xl font-semibold tracking-tight"
      >
        <svg width="26" height="26" viewBox="0 0 22 22" aria-hidden="true">
          <path className="fill-target" d="M0 2h22v3.5H0z" />
          <path className="fill-accent" d="M0 10h22v3.5H0z" />
          <path
            className="fill-stop"
            d="M0 18h6v3.5H0zM8 18h6v3.5H8zM16 18h6v3.5h-6z"
          />
        </svg>
        Tradechamp
      </a>
      {children}
    </header>
  );
}
