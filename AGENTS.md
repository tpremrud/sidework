# Working in SideWork

Before building or changing UI, read [DESIGN.md](DESIGN.md).

## Git checkpoints

- Give each parallel task its own branch and worktree. Continue related changes on that task's branch and draft PR.
- Commit each logical change as soon as it can be reviewed, including documentation, tests, and experiment changes. Run the checks relevant to that change and inspect the staged diff. A reproducing test can be its own commit before the fix.
- Stage the files or hunks for the change you made. Preserve other people's in-progress work. Keep credentials, dependency installs and local caches out of commits.
- Before handing work to another chat, commit your remaining in-scope changes and share the commit and check results. Use as many small commits as the task needs. Keep them on the branch for review and squash the PR when it is time to merge.
