# Reviewing

The root `CLAUDE.md` says which of these a change gets, and when.

**Read first, for each of them:** the spec, `docs/decisions.md`, `CODING_STANDARDS.md`, the root `CLAUDE.md`, and the `CLAUDE.md` of each folder the change touches, if it has one. The owner's decisions in them are settled: challenge one only with a concrete failure.

## Reviewing a spec

Be harsh: assume there is a better way, and try to prove this design wrong.

- Is there a clearly better or simpler way to get the same result? Describe it in enough detail to compare.
- Is each part in the right place? Something that must be right (money, saved trades, signals) belongs where it can be guaranteed. Something that only has to feel good can be best effort in the browser.
- Which promises does the spec make that it can't keep?
- Which assumptions are wrong, which cases does it miss, and what will later tasks need from it?

For each finding: what goes wrong or what is better, the proof or the comparison, and the new text for the spec. Mark a better way "clearly better" or "a matter of taste".

## Making it simpler

Read every function the change adds or touches as a whole, not as a diff. If you also look for bugs, report these suggestions apart from them.

- Would someone new follow it in one read? Which line would make them stop?
- Is there a plainer way: one question per `if`, an early return, a better name, less to remember?
- Is the same thing written twice, or in two styles?
- Does it need to exist?

A suggestion needs no broken rule or failing test. Shorter isn't simpler if it is harder to read. For each suggestion: the code now, your version in full, why it is easier, what it costs, and whether it behaves the same. At most ten, sorted into "clearly better" and "a matter of taste", and up to three places that look complicated but should stay.

## Reviewing a branch

**The goal:** after your review, the owner can merge this without a surprise, now or when the next features build on it. Assume the author, the tests and an earlier reviewer all missed something that matters, and go find it. How is up to you.

**Go beyond reading the diff:**

- Use the change the way the next features will, and try to break it: write throwaway code, feed it input nobody planned for, and follow each changed value to every place that uses it.
- For everything the change promises, in its docs, names and messages, try to make the promise false.
- Check that each test fails when the behaviour it names breaks, then break the code in other ways and see what no test notices. Do this in a copy. Backend tests that need Postgres or Valkey refuse to run in one: for those, break the code in the worktree, one change at a time, and put it back. If two reviewers work at once, only the Claude reviewer does this in the worktree, and only once the builder says the other one is done with the app: it reloads on every change, so code broken on purpose would look like a bug.
- Look at what the change should have touched and didn't.
- Ask whether a much simpler design gives the same result. If so, build enough of it to show it.
- If the change can be seen in the app, also use it, in a browser of your own, at laptop and phone size: compare it with the spec, and try to break it as an impatient user would. If you have no browser, say so in the report, and use the builder's screenshots if there are any.

**Cover at least these.** They are where to start, not where to stop:

1. **Bugs:** wrong results, edge cases, what happens when something fails, security, slow queries.
2. **Architecture:** each thing is in the right file, and the change follows the rules in the `CLAUDE.md` files that no test checks, such as "Queries across features" in `backend/CLAUDE.md`.
3. **Consistency:** compare with older code that does the same kind of job. A new pattern needs a reason.
4. **Code to cut:** anything unused, built for later, or already done by Python, Postgres or a library we have. Try a cut before suggesting it. For each query that writes, name every condition and what breaks without it. If one only saves a write, or an `if` in the caller does the same, propose the plain version. A condition stays in the query if another request could change the row between the `if` and the write, or if it checks who owns the row.
5. **Slop:** anything that breaks `CODING_STANDARDS.md`, and checks for things that can't happen.

**Report** every real problem, not only the first or the worst. For each: the file and line, what goes wrong, the proof, the fix, and **must fix** or **minor**. Prove it by running something, or by quoting the rule it breaks. If you can't, mark it "not proven" and say what would settle it. Leave taste that no rule covers to "Making it simpler", and skip tricks nobody would write by accident. If you find nothing, say what you tried. Leave the repo as you found it.
