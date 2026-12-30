import { TIMEFRAMES } from "@/features/market-data/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

type TimeframeButtonsProps = {
  selected: Timeframe;
  onSelect: (timeframe: Timeframe) => void;
  className: string;
};

export function TimeframeButtons({
  selected,
  onSelect,
  className,
}: TimeframeButtonsProps) {
  return (
    <fieldset className={className}>
      <legend className="sr-only">Timeframe</legend>
      {TIMEFRAMES.map((timeframe) => (
        <button
          key={timeframe}
          type="button"
          aria-pressed={timeframe === selected}
          onClick={() => onSelect(timeframe)}
          className="min-h-11 flex-1 rounded-lg px-3 font-medium text-soft hover:bg-panel aria-pressed:bg-raised aria-pressed:text-accent"
        >
          {timeframe}
        </button>
      ))}
    </fieldset>
  );
}
