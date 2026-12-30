import { type ReactNode, Suspense } from "react";

import { ReloadButton } from "@/components/buttons/reload-button";
import { BackButtonGuard } from "@/components/layout/back-button-guard";
import { SiteHeader } from "@/components/layout/site-header";
import { getCurrentUser } from "@/features/auth/current-user";
import {
  API_UNAVAILABLE_MESSAGE,
  unexpectedErrorMessage,
} from "@/lib/api/error-messages";
import type { UserResponse } from "@/lib/api/generated";

type ProtectedPageProps = {
  /** The page. Only called for a user who is logged in. */
  children: (user: UserResponse) => ReactNode;
};

/** Every page that needs a login is one of these. Never put it in a layout: Next.js doesn't run those for each page. */
export function ProtectedPage({ children }: ProtectedPageProps) {
  return (
    <Suspense fallback={<Notice>Loading...</Notice>}>
      <LoggedInContent>{children}</LoggedInContent>
    </Suspense>
  );
}

async function LoggedInContent({ children }: ProtectedPageProps) {
  const currentUser = await getCurrentUser();

  switch (currentUser.status) {
    case "signed-in":
      return <BackButtonGuard>{children(currentUser.user)}</BackButtonGuard>;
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
