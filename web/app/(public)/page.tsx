export default function LandingPage() {
  return (
    <main className="p-8">
      <h1 className="mb-4 text-2xl font-bold">
        Algo signals that come with a way out.
      </h1>
      {/* Plain links, not `<Link>`: see `LoginForm`. */}
      <nav className="flex gap-4">
        <a href="/login" className="underline">
          Log in
        </a>
        <a href="/signup" className="underline">
          Sign up
        </a>
      </nav>
    </main>
  );
}
