import {
  defaultHorzScaleBehavior,
  type IHorzScaleBehavior,
  TickMarkType,
  type Time,
  type TimeScalePoint,
  type UTCTimestamp,
} from "lightweight-charts";

import {
  formatClock,
  formatDayPart,
} from "@/features/market-data/chart/time-format";
import type { Timeframe } from "@/lib/api/generated";

const SECOND_MS = 1000;
const MINUTE_SECONDS = 60;

type WeighablePoint = Parameters<
  IHorzScaleBehavior<Time>["fillWeightsForPoints"]
>[0][number];

/**
 * The library marks the start of a day, month or year at midnight UTC. This one does it at the viewer's own midnight,
 * except on 1d, whose candles are UTC days.
 *
 * Uses only the library's public methods: its own fields have other names in its production build.
 */
export class LocalTimeScale extends defaultHorzScaleBehavior() {
  timeframe: Timeframe = "1h";

  override fillWeightsForPoints(
    points: readonly WeighablePoint[],
    startIndex: number,
  ): void {
    if (this.timeframe === "1d") {
      super.fillWeightsForPoints(points, startIndex);
      return;
    }

    // A mark depends on the candle before it too, so one more is copied.
    const copyFrom = Math.max(0, startIndex - 1);
    const shiftedPoints = points
      .slice(copyFrom)
      .map((point) => ({ ...point, time: this.shiftedToLocal(point) }));
    super.fillWeightsForPoints(shiftedPoints, startIndex - copyFrom);

    shiftedPoints.forEach(({ timeWeight }, index) => {
      const point = points[copyFrom + index];
      if (point && copyFrom + index >= startIndex) {
        point.timeWeight = timeWeight;
      }
    });
  }

  private shiftedToLocal({ time }: TimeScalePoint): TimeScalePoint["time"] {
    const seconds = Number(this.key(time));
    const minutesBehindUtc = new Date(seconds * SECOND_MS).getTimezoneOffset();
    const shiftedSeconds = seconds - minutesBehindUtc * MINUTE_SECONDS;
    return this.convertHorzItemToInternal(shiftedSeconds as UTCTimestamp);
  }
}

/** What the time axis writes at a mark. */
export function formatTimeMark(
  time: number,
  markType: TickMarkType,
  timeframe: Timeframe,
): string {
  switch (markType) {
    case TickMarkType.Year:
      return formatDayPart(time, timeframe, "year");
    case TickMarkType.Month:
      return formatDayPart(time, timeframe, "month");
    case TickMarkType.DayOfMonth:
      return formatDayPart(time, timeframe, "day");
    case TickMarkType.Time:
    case TickMarkType.TimeWithSeconds:
      return formatClock(time);
  }
}
