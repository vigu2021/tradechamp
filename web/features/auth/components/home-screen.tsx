import Link from "next/link";

import { SiteHeader } from "@/components/layout/site-header";
import { LogoutButton } from "@/features/auth/components/logout-button";
import type { UserResponse } from "@/lib/api/generated";

export function HomeScreen({ user }: { user: UserResponse }) {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <h1 className="mb-4 text-3xl font-[520] tracking-tight">Home</h1>
        <p>{user.email}</p>
        <p className="mb-4">Role: {user.role}</p>
        <div className="flex flex-wrap items-start gap-3">
          <Link
            href="/chart"
            className="flex min-h-11 items-center rounded-lg bg-accent px-4 font-bold text-accent-ink hover:bg-accent-hover"
          >
            Open chart
          </Link>
          {user.role === "admin" && (
            <Link
              href="/watchlist"
              className="flex min-h-11 items-center rounded-lg border border-edge px-4 font-medium hover:bg-raised"
            >
              Watchlist
            </Link>
          )}
          <LogoutButton />
        </div>
      </main>
    </>
  );
}
