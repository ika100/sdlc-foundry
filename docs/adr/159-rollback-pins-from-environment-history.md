# ADR-159: Rollback pins from environment history

**Status:** Proposed (2026-12-19)

## Context

When a version misbehaved in staging or prod, a person had to find the PR that pinned it and revert it by hand. A revert of a
promotion that pinned several components rolls all of them back, and nothing checked that the older image still exists.
Promoting the old version does not work for prod either, because staging already runs a newer build.
The full design is in the [spec](../specs/256-roll-back-a-component-in-one-environment/design.md).

## Decision

A rollback is a pin PR to a version the environment's own pin history shows, gated like a promotion, never a git revert

## Consequences

- Easier: one command rolls back only the named components of one environment, and later unrelated changes stay.
- Harder: the pin history in git is now an input of an operation, so the path of a pin file cannot change without care.
- A later change must keep the gates of a promotion: a stated reason, an explicit yes for prod, and a check that the image
  still exists. A rollback moves the image only; it does not undo a database migration.
