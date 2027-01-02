import { useEffect, useEffectEvent, useRef } from "react";

import { Sheet } from "@/components/dialogs/sheet";
import { HELP_KEY, MOUSE_MOVES, SHORTCUTS } from "@/features/chart/shortcuts";

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const titleRef = useRef<HTMLHeadingElement>(null);
  const closeOnHelpKey = useEffectEvent((event: KeyboardEvent) => {
    const { key, repeat, ctrlKey, altKey, metaKey } = event;
    const isBrowserShortcut = ctrlKey || altKey || metaKey;
    // The press that opened the window may still be held down.
    if (key === HELP_KEY && !repeat && !isBrowserShortcut) {
      onClose();
    }
  });
  useEffect(() => {
    // The browser would start on the close button, and draw its bright outline.
    titleRef.current?.focus();
    const listener = (event: KeyboardEvent) => closeOnHelpKey(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  return (
    <Sheet label="Keyboard shortcuts" onClose={onClose} className="md:mx-auto">
      <div className="flex items-center justify-between pt-2 pr-2 pl-4 md:pt-3 md:pr-3">
        <h2
          ref={titleRef}
          tabIndex={-1}
          className="text-lg font-semibold outline-none"
        >
          Keyboard shortcuts
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="flex size-11 items-center justify-center rounded-lg text-soft hover:bg-raised md:size-8"
        >
          <svg
            width="12"
            height="12"
            aria-hidden="true"
            className="stroke-current stroke-2"
          >
            <path d="M1 1l10 10M11 1L1 11" />
          </svg>
        </button>
      </div>
      <div className="max-h-[70dvh] overflow-y-auto px-4 pt-1 pb-4">
        <dl>
          {SHORTCUTS.map(({ keyLabel, name }) => (
            <InputLine key={keyLabel} input={keyLabel} name={name} />
          ))}
        </dl>
        <h3 className="mt-4 mb-2 font-semibold">Mouse</h3>
        <dl>
          {MOUSE_MOVES.map(({ input, name }) => (
            <InputLine key={input} input={input} name={name} />
          ))}
        </dl>
      </div>
    </Sheet>
  );
}

function InputLine({ input, name }: { input: string; name: string }) {
  return (
    <div className="flex flex-row-reverse items-center justify-between py-0.5 text-sm">
      <dt>
        <kbd className="inline-block min-w-7 rounded border border-edge bg-raised px-1.5 py-0.5 text-center font-sans text-xs">
          {input}
        </kbd>
      </dt>
      <dd className="text-soft">{name}</dd>
    </div>
  );
}
