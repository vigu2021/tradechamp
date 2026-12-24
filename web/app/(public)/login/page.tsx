import type { Metadata } from "next";

import { LoginForm } from "@/features/auth/components/login-form";

export const metadata: Metadata = { title: "Log in | Tradechamp" };

export default function LoginPage() {
  return (
    <main className="p-8">
      <LoginForm />
    </main>
  );
}
