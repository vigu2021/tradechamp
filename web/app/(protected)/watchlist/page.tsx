import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { SiteHeader } from "@/components/layout/site-header";
import { requireUser } from "@/features/auth/current-user";
import { WatchlistScreen } from "@/features/market-data/watchlist/components/watchlist-screen";

export const metadata: Metadata = { title: "Watchlist | Tradechamp" };

/** Only for an admin: the API refuses anyone else too. */
export default async function WatchlistPage() {
  const user = await requireUser();
  if (user.role !== "admin") {
    redirect("/home");
  }

  return (
    <>
      <SiteHeader />
      <WatchlistScreen />
    </>
  );
}
