import type { ReactNode } from "react";

import { BackButtonGuard } from "@/components/layout/back-button-guard";

/** Never check the login here: Next.js doesn't run a layout again when moving between its pages. */
export default function ProtectedLayout({ children }: { children: ReactNode }) {
  return <BackButtonGuard>{children}</BackButtonGuard>;
}
