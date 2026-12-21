**The build removes an agent's worktree once its branch is merged or set aside (#1585).** Phase 2.4 step 4 now covers a task set aside after a merge conflict as well as a merged one: `git worktree remove` without `--force` (a worktree with uncommitted changes stays and is named in the report), then `git branch -D` of its `worktree-agent-*` branch, so that `.claude/worktrees/` no longer fills up. Plugin `component` 1.36.1.

Caused by: unknown
