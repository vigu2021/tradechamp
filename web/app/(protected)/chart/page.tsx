import type { Metadata } from "next";

import { ProtectedPage } from "@/features/auth/components/protected-page";
import { ChartScreen } from "@/features/market-data/components/chart-screen";

export const metadata: Metadata = { title: "Chart | Tradechamp" };

export default function ChartPage() {
  return <ProtectedPage>{() => <ChartScreen />}</ProtectedPage>;
}
