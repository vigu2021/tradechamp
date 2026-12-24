import type { Metadata } from "next";
import { Suspense } from "react";

import { AuthScreen } from "@/features/auth/components/auth-screen";
import { RedirectIfLoggedIn } from "@/features/auth/components/redirect-if-logged-in";
import { SignupForm } from "@/features/auth/components/signup-form";

export const metadata: Metadata = { title: "Sign up | Tradechamp" };

export default function SignupPage() {
  return (
    <AuthScreen>
      <Suspense>
        <RedirectIfLoggedIn />
      </Suspense>
      <SignupForm />
    </AuthScreen>
  );
}
