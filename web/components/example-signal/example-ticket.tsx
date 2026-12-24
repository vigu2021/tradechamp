import { ENTRY, STOP, TARGET } from "@/components/example-signal/candles";
import { ExampleStatus } from "@/components/example-signal/example-status";
import { ENDS_AT, type Moment } from "@/components/example-signal/timeline";

const LEVELS = [
  { name: "Stop", price: STOP },
  { name: "Entry", price: ENTRY },
  { name: "Target", price: TARGET },
];

/** The example trade in numbers. Decoration on top of a form, so screen readers skip it. */
export function ExampleTicket({ moment }: { moment: Moment }) {
  const isWatching = moment.status === "watching";
  // Only while it plays: a picture that starts finished shouldn't fade in.
  const fade = moment.clock < ENDS_AT ? "transition-opacity duration-500" : "";
  const markerPrice = isWatching ? ENTRY : moment.price;

  return (
    <div
      aria-hidden="true"
      className="rounded-t-2xl border-b border-dashed border-edge px-5 pt-4 pb-3.5 md:px-8 md:pt-5 md:pb-4.5 wide:bg-ticket wide:pt-6 wide:pb-5"
    >
      <div className="flex items-baseline justify-between gap-4">
        <p>
          <b className="text-lg font-semibold tracking-tight wide:text-xl">
            BTC/USDT
          </b>{" "}
          <span className="text-sm text-soft max-[22rem]:hidden sm:text-[0.9375rem]">
            Spot long
          </span>
        </p>
        <ExampleStatus moment={moment} />
      </div>

      <div
        className={`relative mt-3.5 mb-2 flex h-[3px] gap-1 md:mt-4 md:mb-2.5 wide:mt-5 wide:mb-3 wide:h-1 ${fade} ${isWatching ? "opacity-45" : ""}`}
      >
        <span className="w-1/3 rounded-full bg-stop" />
        <span className="flex-1 rounded-full bg-target" />
        <span
          className={`absolute top-1/2 size-[11px] -translate-1/2 rounded-full bg-ink ring-3 ring-panel wide:size-[13px] wide:shadow-[0_0_0_7px_#edf2f926] wide:ring-ticket ${fade} ${isWatching ? "opacity-0" : ""}`}
          style={{
            left: `${((markerPrice - STOP) / (TARGET - STOP)) * 100}%`,
          }}
        />
      </div>

      <dl className="grid grid-cols-[33.333%_1fr_auto]">
        {LEVELS.map(({ name, price }) => (
          <div key={name} className="last:text-right">
            <dt className="text-sm text-soft">{name}</dt>
            <dd
              className={`font-semibold tracking-tight wide:text-lg ${fade} ${isWatching ? "opacity-0" : ""}`}
            >
              {price.toLocaleString("en-US")}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
