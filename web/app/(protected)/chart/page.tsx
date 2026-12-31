import type { Metadata } from "next";

import { requireUser } from "@/features/auth/current-user";
import { ChartScreen } from "@/features/chart/components/chart-screen";

export const metadata: Metadata = { title: "Chart | Tradechamp" };

export default async function ChartPage() {
  await requireUser();
  return <ChartScreen />;
}
