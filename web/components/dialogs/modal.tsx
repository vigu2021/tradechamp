"use client";

import {
  type CSSProperties,
  type ReactNode,
  useLayoutEffect,
  useRef,
} from "react";

type ModalProps = {
  label: string;
  onClose: () => void;
  className: string;
  style?: CSSProperties;
  children: ReactNode;
};

/** A dialog that is open for as long as it is rendered. Escape and a click beside it close it. */
export function Modal({
  label,
  onClose,
  className,
  style,
  children,
}: ModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  // Closed before React removes it, so the browser gives the focus back to the button that opened it.
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    // Without this, a phone's keyboard would cover half of it at once.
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
        event.preventDefault();
        onClose();
      }
    };
    dialog?.addEventListener("click", closeOnBackdrop);
    dialog?.addEventListener("contextmenu", closeOnBackdrop);
    return () => {
      dialog?.removeEventListener("click", closeOnBackdrop);
      dialog?.removeEventListener("contextmenu", closeOnBackdrop);
    };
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
      className={`text-ink outline-none ${className}`}
      style={style}
    >
      {children}
    </dialog>
  );
}
