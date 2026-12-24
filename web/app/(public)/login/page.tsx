import type { Metadata } from "next";
import { Suspense } from "react";

import { LoginForm } from "@/features/auth/components/login-form";
import { RedirectIfLoggedIn } from "@/features/auth/components/redirect-if-logged-in";

export const metadata: Metadata = { title: "Log in | Tradechamp" };

export default function LoginPage() {
  return (
    <main className="p-8">
      <Suspense>
        <RedirectIfLoggedIn />
      </Suspense>
      <LoginForm />
    </main>
  );
}
