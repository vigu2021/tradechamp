"use client";

import { Modal } from "@/components/dialogs/modal";

/** In pixels from the top left corner of the page. */
export type MenuPlace = { x: number; y: number };

type ChartMenuProps = {
  place: MenuPlace;
  onReset: () => void;
  onClose: () => void;
};

/** What a right click on the chart opens. */
export function ChartMenu({ place, onReset, onClose }: ChartMenuProps) {
  return (
    <Modal
      label="Chart options"
      onClose={onClose}
      className="m-0 w-56 rounded-xl border border-edge bg-panel p-0 shadow-2xl backdrop:bg-transparent"
      // Near the right or bottom edge it moves inwards, so all of it stays on screen.
      style={{
        left: `min(${place.x}px, 100vw - 14.5rem)`,
        top: `min(${place.y}px, 100dvh - 4.5rem)`,
      }}
    >
      <div className="p-1.5">
        <button
          type="button"
          aria-label="Reset chart"
          aria-keyshortcuts="Alt+R"
          onClick={onReset}
          className="flex min-h-11 w-full items-center justify-between rounded-lg px-3 hover:bg-raised"
        >
          Reset chart
          <kbd className="font-sans text-sm text-soft">Alt+R</kbd>
        </button>
      </div>
    </Modal>
  );
}
