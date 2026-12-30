import { LogoMark } from "@/components/layout/logo-mark";

/** The logo drawing itself, line by line. It waits a moment first, so a quick load shows no flash. */
export function LoadingMark() {
  return (
    <div className="flex animate-appear flex-col items-center gap-4 text-sm text-soft [&_path:nth-child(2)]:[animation-delay:150ms] [&_path:nth-child(3)]:[animation-delay:300ms] motion-safe:[&_path]:animate-draw-line [&_svg]:size-11">
      <LogoMark />
      Loading...
    </div>
  );
}
