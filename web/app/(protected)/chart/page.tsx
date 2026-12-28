import type { Metadata } from "next";
import { type ReactNode, Suspense } from "react";

import { BackButtonGuard } from "@/components/layout/back-button-guard";
import { SiteHeader } from "@/components/layout/site-header";
import { getCurrentUser } from "@/features/auth/current-user";
import { ChartScreen } from "@/features/market-data/components/chart-screen";
import { ReloadButton } from "@/features/market-data/components/reload-button";
import {
  API_UNAVAILABLE_MESSAGE,
  unexpectedErrorMessage,
} from "@/lib/api/error-messages";

export const metadata: Metadata = { title: "Chart | Tradechamp" };

export default function ChartPage() {
  return (
    <Suspense fallback={<Notice>Loading...</Notice>}>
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
      return <Failure text={API_UNAVAILABLE_MESSAGE} />;
    case "failed":
      return <Failure text={unexpectedErrorMessage(currentUser.requestId)} />;
  }
}

function Failure({ text }: { text: string }) {
  return (
    <Notice>
      {text} <ReloadButton />
    </Notice>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <p>{children}</p>
      </main>
    </>
  );
}
