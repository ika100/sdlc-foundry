# ADR-170: Remote slots pull model

**Status:** Proposed (2026-12-22)

## Context

The dispatcher ran every unit on its own machine. An owner who wanted units built in containers or on a second machine had to
give up its budget, holds, answers and run records. The platform should stay without a server or network API, and a lost
machine should not lose the progress of a unit.
The full design is in the [spec](../specs/265-remote-slots-claim-and-report-dispatcher/design.md).

## Decision

Remote slots pull dispatcher units through two schema'd JSON documents (claim, outcome); progress travels on the unit branch with a committed ship checkpoint that the next build removes

## Consequences

- Easier: a plain script can add a build machine, and a fresh slot resumes a lost unit from its branch.
- Harder: the claim and the outcome are public documents, so their fields can only be added to within a schema version.
- Harder: a lease has no renewal, so a build that outlives it counts as unfinished.
- A later change must keep merging on the dispatcher's machine, because its merge lock does not reach other machines, and must
  keep the checkpoint file out of the pull request that lands.
