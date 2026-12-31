"use client";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { SiteHeader } from "@/components/layout/site-header";
import { generalErrorMessage } from "@/lib/api/error-messages";

type ProtectedErrorProps = {
  /** For a failure on the server, Next.js hides what it was. The server's log has it. */
  error: unknown;
  retry: () => void;
};

export default function ProtectedError({ error, retry }: ProtectedErrorProps) {
  return (
    <>
      <SiteHeader />
      <main className="px-6 py-4 md:px-8">
        <p>
          {generalErrorMessage(error)} <TryAgainButton onClick={retry} />
        </p>
      </main>
    </>
  );
}
