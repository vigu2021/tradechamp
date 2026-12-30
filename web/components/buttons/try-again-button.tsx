export function TryAgainButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="pointer-events-auto min-h-11 rounded-lg px-3 font-semibold text-accent hover:bg-raised"
    >
      Try again
    </button>
  );
}
