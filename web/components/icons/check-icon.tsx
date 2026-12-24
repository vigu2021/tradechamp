/** Marks something as done, so it never relies on colour alone. */
export function CheckIcon() {
  return (
    <svg
      viewBox="0 0 18 18"
      aria-hidden="true"
      className="mt-[3.5px] size-[17px] flex-none fill-none stroke-success stroke-[2.2]"
    >
      <path d="M3.5 9.5l3.7 3.7 7.3-8" />
    </svg>
  );
}
