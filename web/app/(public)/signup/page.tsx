import type { Metadata } from "next";

import { SignupForm } from "@/features/auth/components/signup-form";

export const metadata: Metadata = { title: "Sign up | Tradechamp" };

export default function SignupPage() {
  return (
    <main className="p-8">
      <SignupForm />
    </main>
  );
}
