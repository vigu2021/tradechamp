import { describe, expect, it } from "vitest";

import {
  CANDLES_BEFORE_ENTRY,
  CANDLES_TO_TARGET,
  CANDLES_WHILE_OPEN,
} from "@/components/example-signal/candles";
import {
  ENDS_AT,
  momentAt,
  OPENS_AT,
} from "@/components/example-signal/timeline";

describe("momentAt", () => {
  it("starts by watching, with the last candles still to come", () => {
    const moment = momentAt(0, CANDLES_TO_TARGET);

    expect(moment.status).toBe("watching");
    expect(moment.candlesBefore).toHaveLength(CANDLES_BEFORE_ENTRY.length - 5);
    expect(moment.candlesAfter).toEqual([]);
  });

  it("opens when the last candle closes at the entry price", () => {
    expect(momentAt(OPENS_AT - 0.01, CANDLES_TO_TARGET).status).toBe(
      "watching",
    );

    const moment = momentAt(OPENS_AT, CANDLES_TO_TARGET);
    expect(moment.status).toBe("open");
    expect(moment.candlesBefore).toEqual(CANDLES_BEFORE_ENTRY);
    expect(moment.candlesBefore.at(-1)?.[3]).toBe(90_000);
  });

  it("ends at the target on the landing page", () => {
    expect(momentAt(ENDS_AT - 0.01, CANDLES_TO_TARGET).status).toBe("open");

    const moment = momentAt(ENDS_AT, CANDLES_TO_TARGET);
    expect(moment.status).toBe("target");
    expect(moment.price).toBe(92_400);
    expect(moment.candlesAfter).toEqual(CANDLES_TO_TARGET);
  });

  it("ends still open next to the forms", () => {
    const moment = momentAt(ENDS_AT, CANDLES_WHILE_OPEN);

    expect(moment.status).toBe("open");
    expect(moment.price).toBe(90_801);
  });

  it("draws a candle half formed when half of its time has passed", () => {
    // The last candle before the entry takes 0.8 seconds: 89,610 to 90,000, down to 89,535 on the way.
    const { candlesBefore } = momentAt(OPENS_AT - 0.4, CANDLES_TO_TARGET);
    const [open, high, low, close] = candlesBefore.at(-1) ?? [];

    expect(open).toBe(89_610);
    expect(close).toBeCloseTo(89_805);
    expect(high).toBeCloseTo(89_805);
    expect(low).toBeCloseTo(89_572.5);
  });

  it("never draws a forming candle beyond its final highest and lowest price", () => {
    for (let clock = 0; clock < ENDS_AT; clock += 0.05) {
      const { candlesAfter } = momentAt(clock, CANDLES_TO_TARGET);
      candlesAfter.forEach(([, high, low], index) => {
        const [, finalHigh, finalLow] = CANDLES_TO_TARGET[index];
        expect(high).toBeLessThanOrEqual(finalHigh);
        expect(low).toBeGreaterThanOrEqual(finalLow);
      });
    }
  });
});
