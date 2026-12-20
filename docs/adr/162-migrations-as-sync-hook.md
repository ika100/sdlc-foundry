# ADR-162: Migrations as sync hook

**Status:** Proposed (2026-12-20)

## Context

A component with a database needs its schema migrated on each release. Argo CD
PreSync hooks run before the sync creates the component's remote secrets, so on
a first deploy a PreSync Job would wait for secrets that do not exist yet (600 s).
Each component has its own Argo CD Application, so a hook runs only on its own
syncs. Spec 259.

## Decision

A component's database migration runs as an Argo CD Sync hook Job (wave 1) in its own application, before its Deployment (wave 2); a failed migration fails the sync and keeps the old version

## Consequences

- A migrating component's Deployment moves to wave 2; the Job is wave 1.
- The failed Job is kept (no auto-delete), so status can name it and
  `kubectl logs` works. The Job itself never retries; ship and promotion waits
  end red at the first failure.
- Argo CD's sync retry, where enabled, may run a failed hook again.
- Rejected: PreSync hook (first-deploy secret wait).
