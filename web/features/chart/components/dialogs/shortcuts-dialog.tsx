import { Sheet } from "@/components/dialogs/sheet";
import { MOUSE_MOVES, SHORTCUTS } from "@/features/chart/shortcuts";

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  return (
    <Sheet label="Keyboard shortcuts" onClose={onClose} className="md:mx-auto">
      <div className="max-h-[80dvh] overflow-y-auto p-4">
        <h2 className="mb-3 text-lg font-semibold">Keyboard shortcuts</h2>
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
