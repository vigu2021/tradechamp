import { TIMEFRAMES } from "@/features/chart/timeframes";
import type { Timeframe } from "@/lib/api/generated";

/** What a shortcut can do to the chart page. */
export type ChartActions = {
  openTimeframe: (timeframe: Timeframe) => void;
  openPicker: () => void;
  openGoTo: () => void;
  openShortcuts: () => void;
  resetChart: () => void;
  goToNewest: () => void;
  /** A share of the screen: negative moves to older candles. */
  move: (screenShare: number) => void;
  zoom: (direction: "in" | "out") => void;
};

export type Shortcut = {
  /** As `KeyboardEvent.key` names them, in lower case. */
  keys: string[];
  /** The key as people see it. */
  keyLabel: string;
  name: string;
  run: (actions: ChartActions) => void;
  /** Holding the key down keeps running it. */
  canRepeat?: boolean;
  isInMenu?: boolean;
};

const MOVE_SCREEN_SHARE = 0.1;

/** Opens the help window, and closes it again. */
export const HELP_KEY = "?";

/** Every key of the chart. The page, the help window and the right-click menu all read this list. */
export const SHORTCUTS: Shortcut[] = [
  ...TIMEFRAMES.map((timeframe, index) => ({
    keys: [String(index + 1)],
    keyLabel: String(index + 1),
    name: `${timeframe} candles`,
    run: (actions: ChartActions) => actions.openTimeframe(timeframe),
  })),
  {
    keys: ["/"],
    keyLabel: "/",
    name: "Choose a coin",
    run: (actions) => actions.openPicker(),
  },
  {
    keys: ["g"],
    keyLabel: "G",
    name: "Go to a date",
    run: (actions) => actions.openGoTo(),
  },
  {
    keys: ["r"],
    keyLabel: "R",
    name: "Reset chart",
    run: (actions) => actions.resetChart(),
    isInMenu: true,
  },
  {
    keys: ["end"],
    keyLabel: "End",
    name: "Newest candle",
    run: (actions) => actions.goToNewest(),
  },
  {
    keys: ["arrowleft"],
    keyLabel: "←",
    name: "Older candles",
    run: (actions) => actions.move(-MOVE_SCREEN_SHARE),
    canRepeat: true,
  },
  {
    keys: ["arrowright"],
    keyLabel: "→",
    name: "Newer candles",
    run: (actions) => actions.move(MOVE_SCREEN_SHARE),
    canRepeat: true,
  },
  {
    // On a US keyboard, "+" is "=" with Shift.
    keys: ["+", "="],
    keyLabel: "+",
    name: "Zoom in",
    run: (actions) => actions.zoom("in"),
    canRepeat: true,
  },
  {
    keys: ["-"],
    keyLabel: "-",
    name: "Zoom out",
    run: (actions) => actions.zoom("out"),
    canRepeat: true,
  },
  {
    keys: [HELP_KEY],
    keyLabel: HELP_KEY,
    name: "Keyboard shortcuts",
    run: (actions) => actions.openShortcuts(),
    isInMenu: true,
  },
];

/** What the mouse does, only for the help window: the chart library handles it. */
export const MOUSE_MOVES = [
  { input: "Scroll", name: "Zoom in and out" },
  { input: "Drag", name: "Move the chart" },
  { input: "Right click", name: "Chart options" },
];

/** Undefined while someone types or has a window open, and for the browser's own shortcuts, such as Ctrl+R. */
export function findShortcut(event: KeyboardEvent): Shortcut | undefined {
  const { key, target } = event;
  const isTyping =
    target instanceof Element &&
    target.closest("input, textarea, select") !== null;
  // Not where the key was pressed: Tab can take the focus out of a window.
  const isWindowOpen = document.querySelector("dialog[open]") !== null;
  if (isTyping || isWindowOpen || isBrowserShortcut(event)) {
    return undefined;
  }

  return SHORTCUTS.find(({ keys }) => keys.includes(key.toLowerCase()));
}

/** Keys with Ctrl, Alt or Cmd belong to the browser, such as Ctrl+R. */
export function isBrowserShortcut({
  ctrlKey,
  altKey,
  metaKey,
}: KeyboardEvent): boolean {
  return ctrlKey || altKey || metaKey;
}
