# Build: re-planned tasks and re-plan after a conflict

Read from `/component:build` 2.3 for a re-planned task, and for a merge exit 3 or a land re-plan.

## Coder prompt for a re-planned task (2.3)

- A task re-planned after a merge conflict also gets: "This task was re-planned after a merge conflict on `<paths>` with `<with>`. Start from the feature branch, which already contains every merged task. Your earlier attempt is a reference only. Do not merge or cherry-pick it, so that the conflict does not return:" followed by the output of `git diff HEAD...<branch>` (a `kind: land` task: `git diff <base>...<branch> -- <paths>`), with `<branch>` from that state output.

## Re-plan after a conflict (2.4a)

After a batch in which `cplat component build merge` set a task aside (exit 3), re-plan **without asking the user**:

1. Spawn the **architect** (`agents.architect`) with the prompt `**Re-plan mode.**` + `<project-map>` + `SPEC_DIR` + the output of `cplat component build state <id>` (the pending conflicts: task, the task it collided with, the paths) + "Change only `files`, `depends_on` and `parallel_safe` of tasks that are not done, so that merged work stays as it is; anything else is a BLOCKER." Then `cplat platform runs agent spawned architect`.
2. `cplat component build replan-commit <id>`. On exit 1, send its errors to the architect once and call it again.
3. The architect reports a BLOCKER, or the second call also exits 1 → `cplat component build replan-abort <id> --reason '<the blockers or errors>'`, then `cplat platform runs end --outcome escalated --reason '<its ESCALATE line>'` and stop.
4. Exit 0 → continue from the schedule it printed. The set-aside task runs again on top of the merged work.

## Re-plan after a land conflict

After `back to build:` or a `land re-plan: pending` line:

1. `cplat component build replan-land <id>`. `NOTHING TO RE-PLAN` → `cplat component ship land`. `STOPPED:` → print it and stop, since `cplat` already escalated.
2. Steps 1-4 above, conflicts `with main`; a `STOPPED:` from `replan-commit` or `replan-abort` ends the same way.
3. Run Phases 2-6 again, since main changed under every task and the spec is back in `building`.
