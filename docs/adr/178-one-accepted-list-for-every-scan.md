# ADR-178: One accepted list for every scan

**Status:** Proposed (2026-12-29)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

Every dependency audit and image scan of a repo reads .trivyignore.yaml; a scanner without an ignore option gets a verdict script; the plain .trivyignore is retired

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
