/** Marks an error, so it never relies on colour alone. */
export function AlertIcon() {
  return (
    <svg
      viewBox="0 0 18 18"
      aria-hidden="true"
      className="mt-[3.5px] size-[17px] flex-none fill-error"
    >
      <path
        fillRule="evenodd"
        d="M9 0a9 9 0 1 1 0 18A9 9 0 0 1 9 0zM7.9 4v6h2.2V4zm0 7.6V14h2.2v-2.4z"
      />
    </svg>
  );
}
