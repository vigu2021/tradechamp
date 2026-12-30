"use client";

import { TryAgainButton } from "@/components/buttons/try-again-button";
import { MessagePage } from "@/components/layout/message-page";
import { generalErrorMessage } from "@/lib/api/error-messages";

type ProtectedErrorProps = {
  /** For a failure on the server, Next.js hides what it was. The server's log has it. */
  error: unknown;
  retry: () => void;
};

export default function ProtectedError({ error, retry }: ProtectedErrorProps) {
  return (
    <MessagePage>
      {generalErrorMessage(error)} <TryAgainButton onClick={retry} />
    </MessagePage>
  );
}
