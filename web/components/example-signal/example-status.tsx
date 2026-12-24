import { ENTRY, STOP } from "@/components/example-signal/candles";
import type { Moment } from "@/components/example-signal/timeline";

const LOOKS: Record<Moment["status"], { text: string; dot: string }> = {
  watching: { text: "text-soft", dot: "border-2 border-current" },
  open: { text: "text-accent", dot: "border-2 border-current" },
  target: { text: "text-target", dot: "bg-current" },
};

/** How the example trade is doing, in R: 1R is what it risks, from entry to stop. */
export function ExampleStatus({ moment }: { moment: Moment }) {
  const { text, dot } = LOOKS[moment.status];

  return (
    <p
      className={`flex items-center gap-2 font-semibold whitespace-nowrap tabular-nums ${text}`}
    >
      <span className={`size-[9px] rounded-full ${dot}`} />
      {labelFor(moment)}
    </p>
  );
}

function labelFor({ status, price }: Moment): string {
  switch (status) {
    case "watching":
      return "Watching";
    case "open": {
      const gain = Math.round(((price - ENTRY) / (ENTRY - STOP)) * 10) / 10;
      return `Open, ${gain < 0 ? "-" : "+"}${Math.abs(gain).toFixed(1)}R`;
    }
    case "target":
      return "Target hit, +2R";
  }
}
