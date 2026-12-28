# ADR-175: Reviewed test corrections wait for one approval

**Status:** Proposed (2026-12-23)

## Context

A frozen acceptance test that cannot pass, or an approved criterion a build has to change, stopped an unattended build once per task and waited hours for a person, or was refused only at the PR. ADR-152 covers deferred approvals that change no assertion; it does not cover a test whose expectations change.

## Decision

A frozen acceptance test an independent review finds wrong, and a criterion change that follows another spec, are recorded as corrections during the build and held for one approval by the person before the merge; a change to the spec's own criteria stops the build.

## Consequences

- The build goes on after a recorded correction; `cplat component ship land` merges nothing while an item is pending, whatever `gates.approve_specs` says.
- A correction keeps the refusals of ADR-152 (no removed test, no changed criterion ids, no added skip, no fewer assertions).
- Only the person approves or rejects; an unattended session is refused.
- A rejected item reverts the file or criterion and reopens its task once.
- Design details: `docs/specs/269-mid-build-test-and-criterion-changes-are/design.md`.
