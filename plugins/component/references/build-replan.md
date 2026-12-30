# Build: re-planned tasks and re-plan after a conflict

Read from build 2.3 and 2.4a.

## Coder prompt for a re-planned task (2.3)

- A task re-planned after a merge conflict also gets: "This task was re-planned after a merge conflict on `<paths>` with `<with>`. Start from the feature branch, with every merged task. Your earlier attempt is a reference only. Do not merge or cherry-pick it, so that the conflict does not return:" and `git diff HEAD...<branch>` (`kind: land`: `git diff <base>...<branch> -- <paths>`).

## Re-plan after a conflict (2.4a)

Re-plan **without asking the user**:

1. Spawn the **architect** (`agents.architect`) with the prompt `**Re-plan mode.**` + `<project-map>` + `SPEC_DIR` + the output of `cplat component build state <id>` + "Change only `files`, `depends_on` and `parallel_safe` of tasks that are not done, so that merged work stays as it is. Add each `unassigned:` path to the `files` of exactly one task, done or not, because cplat reopens it; a path no task fits, or anything else, is a BLOCKER." Then `cplat platform runs agent spawned architect`.
2. `cplat component build replan-commit <id>`. On exit 1, send its errors to the architect once and call it again.
3. The architect reports a BLOCKER, or the second call also exits 1 → `cplat component build replan-abort <id> --reason '<why>'`, `cplat platform runs end --outcome escalated --reason '<its ESCALATE line>'`, stop.
4. Exit 0 → continue from the schedule it printed.

## Re-plan after a land conflict

1. `cplat component build replan-land <id>`: `NOTHING TO RE-PLAN` or `SETTLED` → `cplat component ship land`; `STOPPED:` (also from `replan-commit`, `-abort`, `resolved`) → print it, stop.
2. Steps 1-4 above, conflicts `with main`, then Phases 2-6 again.
