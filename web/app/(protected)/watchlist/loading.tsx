import { LoadingMark } from "@/components/layout/loading-mark";
import { SiteHeader } from "@/components/layout/site-header";

export default function WatchlistLoading() {
  return (
    <div className="flex h-dvh flex-col">
      <SiteHeader />
      <main className="grid flex-1 place-items-center">
        <LoadingMark />
      </main>
    </div>
  );
}
