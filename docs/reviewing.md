# Reviewing a branch

**Read first:** the spec, `CODING_STANDARDS.md`, the root `CLAUDE.md`, and the `CLAUDE.md` of each folder the change touches. The owner's decisions in the spec are settled: challenge one only with a concrete failure.

**Look for:**

1. **Bugs:** wrong results, edge cases, what happens when something fails, security, slow queries.
2. **Architecture:** each thing is in the right file, and the change follows the rules no test checks, such as what a query across features is for.
3. **Consistency:** compare with older code that does the same kind of job. A new pattern needs a reason.
4. **Code to cut:** anything unused, built for later, or already done by Python, Postgres or a library we have.
5. **Slop:** anything that breaks `CODING_STANDARDS.md`, and checks for things that can't happen.
6. **Tests:** each one fails when the behaviour it names breaks. Try it in a copy.

**Prove it:** run code to show a bug, and try a cut before suggesting it. Skip taste.

**Report:** for each finding, the file and line, what goes wrong, the proof and the fix. Don't edit the repo.
