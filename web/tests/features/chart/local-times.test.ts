import type {
  TickMarkType,
  TickMarkWeightValue,
  UTCTimestamp,
} from "lightweight-charts";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  formatTimeMark,
  LocalTimeScale,
} from "@/features/chart/engine/canvas/local-time-scale";
import {
  dayInputValue,
  formatCandleTime,
  startOfDay,
} from "@/features/chart/time-format";
import type { Timeframe } from "@/lib/api/generated";

const BANGKOK = "Asia/Bangkok";
const KOLKATA = "Asia/Kolkata";
const NEW_YORK = "America/New_York";

afterEach(() => vi.unstubAllEnvs());

describe("candle times", () => {
  it.each([
    [BANGKOK, "1h", "Mon 5 Aug 2024 07:00"],
    [NEW_YORK, "1h", "Sun 4 Aug 2024 20:00"],
    [BANGKOK, "1d", "Mon 5 Aug 2024"],
    [NEW_YORK, "1d", "Mon 5 Aug 2024"],
  ] as const)("in %s on %s", (timeZone, timeframe, text) => {
    vi.stubEnv("TZ", timeZone);

    expect(formatCandleTime(Date.parse("2024-08-05T00:00Z"), timeframe)).toBe(
      text,
    );
  });
});

describe("date fields", () => {
  it.each([
    [BANGKOK, "1h", "2024-08-04T17:00Z"],
    [KOLKATA, "1h", "2024-08-04T18:30Z"],
    [NEW_YORK, "1h", "2024-08-05T04:00Z"],
    [NEW_YORK, "1d", "2024-08-05T00:00Z"],
  ] as const)("5 Aug in %s on %s", (timeZone, timeframe, start) => {
    vi.stubEnv("TZ", timeZone);

    expect(startOfDay("2024-08-05", timeframe)).toBe(Date.parse(start));
    expect(dayInputValue(Date.parse(start), timeframe)).toBe("2024-08-05");
  });

  it.each(["", "2024-13-40"])("can't read %j", (day) => {
    expect(startOfDay(day, "1h")).toBeNull();
  });
});

describe("day marks", () => {
  /** How heavy the library makes each mark. A new day weighs more than any hour. */
  function weightsOf(times: string[], timeframe: Timeframe): number[] {
    const timeScale = new LocalTimeScale();
    timeScale.timeframe = timeframe;
    const points = times.map((time) => {
      const timestamp = (Date.parse(time) / 1000) as UTCTimestamp;
      return {
        time: timeScale.convertHorzItemToInternal(timestamp),
        timeWeight: 0 as TickMarkWeightValue,
        originalTime: timestamp,
      };
    });
    timeScale.fillWeightsForPoints(points, 0);
    return points.map(({ timeWeight }) => timeWeight);
  }

  function heaviestOf(times: string[], timeframe: Timeframe): string {
    const weights = weightsOf(times, timeframe).slice(1);
    return times[weights.indexOf(Math.max(...weights)) + 1] ?? "";
  }

  it.each([
    [BANGKOK, "2024-08-05T17:00Z"],
    [NEW_YORK, "2024-08-06T04:00Z"],
    // The day the clock went back, midnight was an hour later than the day before.
    [NEW_YORK, "2024-11-04T05:00Z"],
  ])("are at midnight in %s: %s", (timeZone, midnight) => {
    vi.stubEnv("TZ", timeZone);
    const hour = 3_600_000;
    const times = [-3, -2, -1, 0, 1, 2].map((hours) =>
      new Date(Date.parse(midnight) + hours * hour).toISOString(),
    );

    expect(Date.parse(heaviestOf(times, "1h"))).toBe(Date.parse(midnight));
  });

  it("stay on UTC on 1d, also west of London", () => {
    vi.stubEnv("TZ", NEW_YORK);

    expect(
      heaviestOf(
        ["2024-07-30", "2024-07-31", "2024-08-01", "2024-08-02"],
        "1d",
      ),
    ).toBe("2024-08-01");
  });

  it.each([
    [0, "2024"],
    [1, "Aug"],
    [2, "5"],
    [3, "07:00"],
  ] as [TickMarkType, string][])("mark %i says %s", (markType, text) => {
    vi.stubEnv("TZ", BANGKOK);

    expect(
      formatTimeMark(Date.parse("2024-08-05T00:00Z"), markType, "1h"),
    ).toBe(text);
  });
});
