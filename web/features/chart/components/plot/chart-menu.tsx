import { Modal } from "@/components/dialogs/modal";
import { type ChartActions, SHORTCUTS } from "@/features/chart/shortcuts";

/** In pixels from the top left corner of the page. */
export type MenuPlace = { x: number; y: number };

type ChartMenuProps = {
  place: MenuPlace;
  actions: ChartActions;
  onClose: () => void;
};

/** What a right click on the chart opens. */
export function ChartMenu({ place, actions, onClose }: ChartMenuProps) {
  return (
    <Modal
      label="Chart options"
      onClose={onClose}
      className="m-0 w-56 rounded-xl border border-edge bg-panel p-0 shadow-2xl backdrop:bg-transparent"
      // Near the right or bottom edge it moves inwards, so all of it stays on screen.
      style={{
        left: `min(${place.x}px, 100vw - 14.5rem)`,
        top: `min(${place.y}px, 100dvh - 7.25rem)`,
      }}
    >
      <div className="p-1.5">
        {SHORTCUTS.filter(({ isInMenu }) => isInMenu).map(
          ({ keyLabel, name, run }) => (
            <button
              key={name}
              type="button"
              aria-keyshortcuts={keyLabel}
              onClick={() => {
                onClose();
                run(actions);
              }}
              className="flex min-h-11 w-full items-center justify-between rounded-lg px-3 hover:bg-raised"
            >
              {name}
              <span aria-hidden="true" className="text-sm text-soft">
                {keyLabel}
              </span>
            </button>
          ),
        )}
      </div>
    </Modal>
  );
}
