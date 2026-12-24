import { ExamplePanel } from "@/components/example-signal/example-panel";
import { SiteHeader } from "@/components/layout/site-header";

export default function LandingPage() {
  return (
    <div className="flex min-h-svh flex-col overflow-x-clip">
      <SiteHeader>
        {/* Plain links, not `<Link>`: see `LoginForm`. */}
        <nav
          aria-label="Account"
          className="flex items-center gap-0.5 font-medium whitespace-nowrap sm:gap-2"
        >
          <a
            href="/login"
            className="inline-flex min-h-11 items-center rounded-lg px-3 hover:bg-raised sm:px-4"
          >
            Log in
          </a>
          <a
            href="/signup"
            className="inline-flex min-h-11 items-center rounded-lg bg-accent px-3 text-accent-ink hover:bg-accent-hover sm:px-4"
          >
            Sign up
          </a>
        </nav>
      </SiteHeader>
      <main className="relative flex flex-1 flex-col">
        <h1 className="px-6 pt-4 pb-2 text-[clamp(2.25rem,10.6vw,3.75rem)] leading-[1.08] font-[520] tracking-[-0.03em] text-balance md:absolute md:top-[clamp(1.25rem,6vh,4rem)] md:left-gutter md:z-10 md:max-w-[9.5em] md:p-0 md:text-[clamp(2.625rem,5.4vw,4.75rem)]">
          Algo signals that come with a way out.
        </h1>
        <ExamplePanel />
      </main>
    </div>
  );
}
