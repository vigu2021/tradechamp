import type { Metadata } from "next";
import { Suspense } from "react";

import { BackButtonGuard } from "@/components/layout/back-button-guard";
import { SiteHeader } from "@/components/layout/site-header";
import { getCurrentUser } from "@/features/auth/current-user";
import { ChartScreen } from "@/features/market-data/components/chart-screen";
import {
  API_UNAVAILABLE_MESSAGE,
  unexpectedErrorMessage,
} from "@/lib/api/error-messages";

export const metadata: Metadata = { title: "Chart | Tradechamp" };

export default function ChartPage() {
  return (
    <Suspense fallback={<Notice text="Loading..." />}>
      <Chart />
    </Suspense>
  );
}

async function Chart() {
  const currentUser = await getCurrentUser();

  switch (currentUser.status) {
    case "signed-in":
      return (
        <BackButtonGuard>
          <ChartScreen />
        </BackButtonGuard>
      );
    case "api-unavailable":
      return <Notice text={API_UNAVAILABLE_MESSAGE} />;
    case "failed":
      return <Notice text={unexpectedErrorMessage(currentUser.requestId)} />;
  }
}

function Notice({ text }: { text: string }) {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <p>{text}</p>
      </main>
    </>
  );
}
