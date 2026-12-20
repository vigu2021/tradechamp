import { ApiStatus } from "@/features/health/components/api-status";

export default function Home() {
  return (
    <main className="p-8">
      <h1 className="mb-4 text-2xl font-bold">Tradechamp</h1>
      <ApiStatus />
    </main>
  );
}
