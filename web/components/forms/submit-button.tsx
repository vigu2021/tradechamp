type SubmitButtonProps = {
  label: string;
  busyLabel: string;
  isBusy: boolean;
};

export function SubmitButton({ label, busyLabel, isBusy }: SubmitButtonProps) {
  return (
    <button
      type="submit"
      disabled={isBusy}
      className="mt-1 flex min-h-13 w-full items-center justify-center gap-3 rounded-lg bg-accent font-semibold text-accent-ink enabled:hover:bg-accent-hover disabled:bg-raised disabled:text-ink"
    >
      {isBusy && (
        <span className="size-4.5 animate-spin rounded-full border-[2.5px] border-edge border-t-accent motion-reduce:animate-none" />
      )}
      {isBusy ? busyLabel : label}
    </button>
  );
}
