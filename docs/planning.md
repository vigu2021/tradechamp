# Planning and handing out tasks

For the session that creates issues, hands out tasks or makes worktrees. A session working on one task follows the working rules in the root `CLAUDE.md`.

- The owner chooses the tasks. At most three run at once, each with its own session, issue, branch, worktree and pull request.
- The task's own session does all of its planning: the questions, the spec and the code. The lead session only settles the order and decisions that affect several tasks, and passes them on in the start prompt.
- Once the pull request is open, the owner's questions and changes go to a fresh session in the same worktree, which starts from the pull request and the spec. By then the task's own session is long, and answers from summaries.
- Don't start a new task while two pull requests are waiting for the owner's review.
- Tasks run together only if neither needs the other and they don't change the same files; shared interfaces merge first. Adding a line to a shared list (`app/main.py`, `app/models.py`), a dependency or regenerated files don't count as the same file: the root `CLAUDE.md` says how the second one merges.
- The owner decides which task may add a database migration: the root `CLAUDE.md` allows one at a time, counting work in progress as well as open pull requests.
- Make a worktree with `scripts/worktree.sh new <issue>-<slug> [spec file]`, never by hand: it gets its own databases and ports, and the tests refuse any other. Its end-to-end tests run in CI. Start the task's session inside that folder, so the app shows that task's files and changes.

## Issues

- Every issue has a type (Feature: new behaviour; Bug: something broken; Task: chores, upgrades, docs), area labels (`backend`, `web`, `infra`; `documentation` for doc-only work) and a milestone.
- Milestones are the big steps to v1 (Foundation, Market data, then Signals, Portfolio, Deployment), each created when its work starts.
- For a large milestone, a lead session writes a parent issue and its child issues, and the owner approves them before they are created. A child says what blocks it, how to check it's done, and which files it changes.
