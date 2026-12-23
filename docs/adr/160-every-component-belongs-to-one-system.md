# ADR-160: Every component belongs to one system

**Status:** Proposed (2026-12-15)

## Context

A repo could hold several systems, and a component could exist without a system that lists it. Deploy decisions then depended on the link file instead of on what the repo is. Spec 248 and its design.md set out the forces.

## Decision

Every component belongs to exactly one system, recorded in .platform-app.yml; a system repo holds one system; the system repo's template and shape are called system

## Consequences

- A repo with several systems is refused by the renderer and by `/platform:update`, which prints the split steps.
- Ship, release and token checks decide by shape, not by the link file; a library-only system prints "nothing to deploy".
- `/component:new` needs `--system`; doctor warns about a component no system lists.
- The template and shape `gitops-app` are renamed `system`; old values still read as `system`. The Kubernetes label `managed-by: gitops-app` stays, so rendered workloads are not re-created.
- Breaking for consumers: a 6.0 changelog fragment documents the migration.
