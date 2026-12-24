import type { Metadata } from "next";
import { Suspense } from "react";

import { RedirectIfLoggedIn } from "@/features/auth/components/redirect-if-logged-in";
import { SignupForm } from "@/features/auth/components/signup-form";

export const metadata: Metadata = { title: "Sign up | Tradechamp" };

export default function SignupPage() {
  return (
    <main className="p-8">
      <Suspense>
        <RedirectIfLoggedIn />
      </Suspense>
      <SignupForm />
    </main>
  );
}
