# ADR-106: A release reuses the green ci run of its commit

**Status:** Proposed (2026-11-12)

## Context

`/component:release` ran quality, test and security again, with three agents, on a commit whose CI on `main` had already passed
the same gates. The repeat cost time and tokens and could tell nothing new about the code. Only the dependency audit ages,
because a new advisory can appear after the run.
The full design is in the [spec](../specs/186-the-journey-waits-less/design.md).

## Decision

/component:release skips its local gates when main's ci run on the tagged commit passed every gate within 7 days

## Consequences

- Easier: a release of a commit with a recent green run starts without local gates.
- Harder: the release depends on reading CI. Without a reusable run it falls back to the local gates.
- A later change must keep the 7-day limit, which bounds the age of the audit result, and must judge the latest attempt of the
  run, so that a green rerun counts.
