"use client";

import { type ReactNode, useLayoutEffect, useRef } from "react";

type SheetProps = {
  label: string;
  onClose: () => void;
  /** Where it sits on a wide screen. On a phone it slides up from the bottom. */
  className: string;
  children: ReactNode;
};

/** A dialog that is open for as long as it is rendered. */
export function Sheet({ label, onClose, className, children }: SheetProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  // Closed before React removes it, so the browser gives the focus back to the button that opened it.
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    // Without this, a phone's keyboard would cover half the sheet at once.
    if (window.matchMedia("(pointer: coarse)").matches) {
      dialog?.focus();
    }
    return () => dialog?.close();
  }, []);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    const closeOnBackdrop = (event: MouseEvent) => {
      // The dialog has no padding of its own, so a click on it and nothing inside it is beside it.
      if (event.target === dialog) {
        onClose();
      }
    };
    dialog?.addEventListener("click", closeOnBackdrop);
    return () => dialog?.removeEventListener("click", closeOnBackdrop);
  }, [onClose]);

  return (
    <dialog
      ref={dialogRef}
      tabIndex={-1}
      aria-label={label}
      onClose={(event) => {
        // Late news of an earlier close, when React runs the effect above twice in development.
        if (!event.currentTarget.open) {
          onClose();
        }
      }}
      className={`mt-auto w-full outline-none max-w-none rounded-t-2xl border-t border-edge bg-panel text-ink shadow-2xl backdrop:bg-black/60 max-md:motion-safe:transition-transform max-md:motion-safe:duration-200 max-md:motion-safe:starting:translate-y-full md:mt-15 md:mb-auto md:w-84 md:rounded-xl md:border md:backdrop:bg-transparent ${className}`}
    >
      {children}
    </dialog>
  );
}
