import { Suspense } from "react";

import { BackButtonGuard } from "@/features/auth/components/back-button-guard";
import { LogoutButton } from "@/features/auth/components/logout-button";
import { getCurrentUser } from "@/features/auth/current-user";
import {
  API_UNAVAILABLE_MESSAGE,
  unexpectedErrorMessage,
} from "@/features/auth/error-messages";

export default function HomePage() {
  return (
    <main className="p-8">
      <h1 className="mb-4 text-2xl font-bold">Tradechamp</h1>
      <Suspense fallback={<p>Loading...</p>}>
        <Account />
      </Suspense>
    </main>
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
          <LogoutButton />
        </BackButtonGuard>
      );
    case "api-unavailable":
      return <p>{API_UNAVAILABLE_MESSAGE}</p>;
    case "failed":
      return <p>{unexpectedErrorMessage(currentUser.requestId)}</p>;
  }
}
