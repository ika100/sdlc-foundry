**The dispatcher removes the worktree and local branch of a unit once its work is on `main` (#1584).** Worktrees of merged units piled up: the cleanup forced the removal of done units only and said nothing. It now removes the worktree of a done unit, and of an escalated or stuck unit whose branch is merged, without `--force`; a worktree with uncommitted changes stays and the dispatcher's report names it.

**Action:** none.

Caused by: unknown
