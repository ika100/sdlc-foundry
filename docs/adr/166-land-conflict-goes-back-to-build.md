# ADR-166: Land conflict goes back to build

**Status:** Accepted (2026-12-22, spec 266)
**Amends:** [ADR-089](089-every-merge-into-main-holds-the-repo-merge-lock.md) and [ADR-092](092-a-land-settles-what-has-an-obvious-answer.md) (rule 4) for a ship's land

## Context

Specs 247, 255 and 257 each stopped at landing: their PR conflicted with `main` in a hand-written file, and ADR-092 made that "a human decision". The conflict is not a question for a person. Another PR changed the same code after the tasks were planned, so the tasks that touch it were planned on a stale base.

## Decision

A ship's land sends a conflict in a hand-written file back to the build for a re-plan of the tasks that touch it; no conflict is ever resolved by hand

## Consequences

**Rejected (A2):** revert the tasks' commits, then merge `main`. It throws away work the re-plan can keep, and a revert hides which tasks touched the paths.

- A conflict in a hand-written file no longer stops a ship. `ship land` goes back to the build, which re-plans the tasks that touch the paths on top of `main`, rebuilds, verifies and lands again.
- At most one land re-plan per run (A5); a second conflict escalates with cause `decision`.
- `cplat pr wait --merge` outside a ship is unchanged: it still stops with "rebase is a human decision".
- No conflict is ever resolved by hand: the re-plan takes `main`'s version of the conflicting paths, and the reopened tasks rebuild their change on it.
- Amended 2026-12-23 (spec 266, #1662):
  - A ship's land settles its spec's own `spec.md` and `plan.md`, with main's approved text, this run's status and `done` marks, and both Changelogs; both sides changing the approved text is a person's decision.
  - The re-plan takes the gate samples manifest from main and restamps it after the reopened tasks.
  - A path no task lists goes to the architect, who adds it to exactly one task.
- Amended 2026-12-31 (spec 295): the dispatcher's land of a ship unit and a refused catch-up (`gh pr update-branch`) follow this decision. The land's trial merge decides, a conflicting path goes back to the build, and a `replan` unit runs the architect unattended; no output of a ship's land says "rebase is a human decision".
