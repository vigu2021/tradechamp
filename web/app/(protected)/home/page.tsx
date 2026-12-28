import Link from "next/link";
import { Suspense } from "react";

import { BackButtonGuard } from "@/components/layout/back-button-guard";
import { SiteHeader } from "@/components/layout/site-header";
import { LogoutButton } from "@/features/auth/components/logout-button";
import { getCurrentUser } from "@/features/auth/current-user";
import {
  API_UNAVAILABLE_MESSAGE,
  unexpectedErrorMessage,
} from "@/lib/api/error-messages";

export default function HomePage() {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <h1 className="mb-4 text-3xl font-[520] tracking-tight">Home</h1>
        <Suspense fallback={<p>Loading...</p>}>
          <Account />
        </Suspense>
      </main>
    </>
  );
}

async function Account() {
  const currentUser = await getCurrentUser();

  switch (currentUser.status) {
    case "signed-in":
      return (
        <BackButtonGuard>
          <p>{currentUser.user.email}</p>
          <p className="mb-4">Role: {currentUser.user.role}</p>
          <div className="flex items-start gap-3">
            <Link
              href="/chart"
              className="flex min-h-11 items-center rounded-lg bg-accent px-4 font-bold text-accent-ink hover:bg-accent-hover"
            >
              Open chart
            </Link>
            <LogoutButton />
          </div>
        </BackButtonGuard>
      );
    case "api-unavailable":
      return <p>{API_UNAVAILABLE_MESSAGE}</p>;
    case "failed":
      return <p>{unexpectedErrorMessage(currentUser.requestId)}</p>;
  }
}
