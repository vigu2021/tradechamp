import { LoadingMark } from "@/components/layout/loading-mark";
import { LogoMark } from "@/components/layout/logo-mark";

/** The chart page's empty frame. Its bars are as high as the real ones, so nothing jumps when the chart appears. */
export function ChartLoading() {
  return (
    <div className="flex h-dvh flex-col">
      <div className="flex h-15 flex-none items-center gap-5 border-b border-line px-5 md:px-4">
        <span className="hidden md:block">
          <LogoMark />
        </span>
        <span className="h-6 w-40 rounded-md bg-panel" />
        <span className="hidden h-6 w-72 rounded-md bg-panel md:block" />
      </div>
      <main className="grid flex-1 place-items-center">
        <LoadingMark />
      </main>
      <div className="flex-none border-t border-line pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] md:hidden">
        <div className="h-11" />
      </div>
    </div>
  );
}
