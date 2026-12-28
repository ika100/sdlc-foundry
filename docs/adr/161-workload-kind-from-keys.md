# ADR-161: Workload kind from keys

**Status:** Proposed (2026-12-19)

## Context

The platform rendered every component as a long-lived Deployment with a port, probes and a Service. A nightly report or sync had
to be an external component with a hand-written package, which lost the platform's secrets, resource wiring and security
settings. A new `type: job` would have said a second time what `schedule` already says, and the two could disagree.
The full design is in the [spec](../specs/258-a-component-runs-on-a-schedule-as-a/design.md).

## Decision

A component's workload kind follows from its keys (schedule makes a CronJob), never from a type

## Consequences

- Easier: a scheduled component gets the same pod as a Deployment, minus HTTP, from one key.
- Easier: the kind is the same in every environment, so a promotion always moves the same kind of workload.
- Harder: code that assumes a port, a URL or a Deployment must ask first; smoke tests skip a component without a URL.
- A later change must derive a new workload kind from a key too, and must refuse keys that contradict each other.
