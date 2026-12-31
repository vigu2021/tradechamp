import { ExampleStatus } from "@/components/example-signal/example-status";
import type { Moment } from "@/components/example-signal/timeline";

/** The line under the example graph: what it shows, how the trade is doing, and that it's made up. */
export function ExampleCaption({ moment }: { moment: Moment }) {
  return (
    <div
      aria-hidden="true"
      className="flex items-baseline justify-between gap-5 border-t border-line px-6 pt-3.5 pb-5 md:px-8"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 md:gap-x-6">
        <p className="text-sm text-soft sm:text-[0.9375rem]">
          <b className="text-lg font-semibold tracking-tight text-ink">
            BTC/USDT
          </b>{" "}
          Futures long, range breakout, 1h
        </p>
        <ExampleStatus moment={moment} />
      </div>
      <p className="text-sm whitespace-nowrap text-soft sm:text-[0.9375rem]">
        Example data
      </p>
    </div>
  );
}
