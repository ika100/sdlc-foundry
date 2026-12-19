# ADR-160: Alert notify secrets by named slots

**Status:** Proposed (2026-12-19)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

Alert notifications are sent by the alert poll; their secrets reach the poll step only by name, through fixed slots filled from system.yaml

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
