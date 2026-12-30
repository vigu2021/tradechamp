"use client";

import type { ReactNode } from "react";

import { Modal } from "@/components/dialogs/modal";

type SheetProps = {
  label: string;
  onClose: () => void;
  /** Where it sits on a wide screen. On a phone it slides up from the bottom. */
  className: string;
  children: ReactNode;
};

export function Sheet({ label, onClose, className, children }: SheetProps) {
  return (
    <Modal
      label={label}
      onClose={onClose}
      className={`mt-auto w-full max-w-none rounded-t-2xl border-t border-edge bg-panel shadow-2xl backdrop:bg-black/60 max-md:motion-safe:transition-transform max-md:motion-safe:duration-200 max-md:motion-safe:starting:translate-y-full md:mt-15 md:mb-auto md:w-84 md:rounded-xl md:border md:backdrop:bg-transparent ${className}`}
    >
      {children}
    </Modal>
  );
}
