import { type RefObject, useLayoutEffect, useState } from "react";

import { ENDS_AT } from "@/components/example-signal/timeline";

const PLAYED_KEY = "tradechamp-example-played";
/** A browser stops drawing a tab nobody sees. This makes the animation carry on from there, not skip ahead. */
const LONGEST_STEP_SECONDS = 0.05;

/**
 * Seconds since the example's animation started. It plays once and stops at `ENDS_AT`. It's there from the start
 * for visitors who asked for less motion, when `panelRef` is hidden and, with `oncePerTab`, when it has already
 * played in this tab.
 */
export function useExampleClock({
  oncePerTab,
  panelRef,
}: {
  oncePerTab: boolean;
  panelRef: RefObject<HTMLElement | null>;
}) {
  // Always 0 at first, because the server can't know any of this. The effect corrects it as soon as React runs.
  const [clock, setClock] = useState(0);

  useLayoutEffect(() => {
    const wantsLessMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    const isHidden = panelRef.current?.clientWidth === 0;
    if (wantsLessMotion || isHidden || (oncePerTab && hasPlayed())) {
      setClock(ENDS_AT);
      return;
    }

    let elapsed = 0;
    let previousTime: number | null = null;
    let frameId = requestAnimationFrame(tick);

    function tick(time: number) {
      if (previousTime === null) {
        if (oncePerTab) {
          rememberPlayed();
        }
      } else {
        const step = (time - previousTime) / 1000;
        elapsed += Math.min(LONGEST_STEP_SECONDS, step);
      }
      previousTime = time;
      setClock(Math.min(ENDS_AT, elapsed));

      if (elapsed < ENDS_AT) {
        frameId = requestAnimationFrame(tick);
      }
    }

    return () => cancelAnimationFrame(frameId);
  }, [oncePerTab, panelRef]);

  return clock;
}

/** A browser can refuse storage. Then the animation just plays again. */
function hasPlayed(): boolean {
  try {
    return sessionStorage.getItem(PLAYED_KEY) !== null;
  } catch {
    return false;
  }
}

function rememberPlayed() {
  try {
    sessionStorage.setItem(PLAYED_KEY, "yes");
  } catch {
    // See `hasPlayed`.
  }
}
