# Filler work: spend unused plan on work that can wait

Unused plan is spent on work that can wait. The filler window opens in the last 24 hours before the
weekly reset, when no limit holds and no regular candidate is ready. Filler starts show `(filler)`. In this order:

1. **Filler-only candidates**, in priority order: the ones that match `budget.plan.filler_only` (by default P2 specs and `enhancement`
   issues). Outside the filler window they are held as `held: filler only`.
2. **`budget.plan.filler_tasks`**: each named command runs once per weekly window, in its own worktree. Use it for the benchmark, the
   mutation run or a journey; the commands differ per machine, so the list is empty by default.
3. **Retro drafts**, with `filler_drafts: true`: one run per proposal of the latest weekly retro issue that no spec or open pull request
   answers yet, at most 3 per weekly window, one at a time. Each opens a pull request with a draft spec that tracks the retro issue.
   The pull request stays open for you: the dispatcher never approves or lands it, even with `gates.approve_specs: self`.

`cplat dispatch budget --today N` raises the limit for today only (N above the current limit). It is local state, no file changes, and it ends at
midnight. `cplat dispatch budget --reset-today` takes it back; `cplat dispatch budget` prints the limit of the day ([ADR-119](adr/README.md)).

Back to [the dispatcher](dispatch.md).
