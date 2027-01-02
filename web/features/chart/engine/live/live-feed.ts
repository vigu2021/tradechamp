import type { LiveMinutes } from "@/features/chart/engine/live/live-candles";
import type {
  LiveSocket,
  PriceChange,
} from "@/features/chart/engine/live/live-socket";

/** How long it can be connecting before it counts as lost, so a quick switch says nothing. */
const PATIENCE_MS = 3000;

/** One coin's live minutes, and whether they still are live. Another coin gets a feed of its own. */
export class LiveFeed {
  private live: LiveMinutes = { status: "connecting", minutes: [] };
  private stopFollowing: (() => void) | null = null;
  private readonly patienceTimer: ReturnType<typeof setTimeout>;

  constructor(
    private readonly socket: LiveSocket,
    private readonly instrumentId: number,
    private readonly onChange: (live: LiveMinutes) => void,
  ) {
    this.patienceTimer = setTimeout(
      () => this.update({ status: "lost" }),
      PATIENCE_MS,
    );
  }

  /** Does nothing the second time. */
  connect(): void {
    this.stopFollowing ??= this.socket.followPrice(
      this.instrumentId,
      (change) => this.onPriceChange(change),
    );
  }

  close(): void {
    clearTimeout(this.patienceTimer);
    this.stopFollowing?.();
  }

  private onPriceChange(change: PriceChange): void {
    clearTimeout(this.patienceTimer);
    if (change.type === "minutes") {
      this.update({ status: "live", minutes: change.minutes });
    } else {
      this.update({ status: "lost" });
    }
  }

  private update(changes: Partial<LiveMinutes>): void {
    this.live = { ...this.live, ...changes };
    this.onChange(this.live);
  }
}
