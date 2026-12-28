/** The three lines of a trade plan: target, entry and stop. */
export function LogoMark() {
  return (
    <svg width="26" height="26" viewBox="0 0 22 22" aria-hidden="true">
      <path className="fill-target" d="M0 2h22v3.5H0z" />
      <path className="fill-accent" d="M0 10h22v3.5H0z" />
      <path
        className="fill-stop"
        d="M0 18h6v3.5H0zM8 18h6v3.5H8zM16 18h6v3.5h-6z"
      />
    </svg>
  );
}
