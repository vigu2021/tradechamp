# Reviewing a branch

**Read first:** the spec, `docs/decisions.md`, `CODING_STANDARDS.md`, the root `CLAUDE.md`, and the `CLAUDE.md` of each folder the change touches. The owner's decisions in the spec are settled: challenge one only with a concrete failure.

**Look for:**

1. **Bugs:** wrong results, edge cases, what happens when something fails, security, slow queries.
2. **Architecture:** each thing is in the right file, and the change follows the rules in the `CLAUDE.md` files that no test checks, such as "Queries across features" in `backend/CLAUDE.md`.
3. **Consistency:** compare with older code that does the same kind of job. A new pattern needs a reason.
4. **Code to cut:** anything unused, built for later, or already done by Python, Postgres or a library we have.
5. **Slop:** anything that breaks `CODING_STANDARDS.md`, and checks for things that can't happen.
6. **Tests:** each one fails when the behaviour it names breaks. Try it in a copy. Backend tests that need Postgres or Valkey refuse to run in one: for those, break the code in the worktree, one change at a time, and put it back.

**Prove it:** run code to show a bug, and try a cut before suggesting it. For a broken rule, quote the rule. Skip taste that no rule covers.

**Report:** for each finding, the file and line, what goes wrong, the proof and the fix. Say so if there is nothing. Leave the repo as you found it.
