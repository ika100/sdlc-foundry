# ADR-166: Caller holds

**Status:** Proposed (2026-12-21)

## Context

<!-- why a decision is needed: the forces and constraints -->

## Decision

Any caller holds a dispatcher item with cplat dispatch hold; the hold is steering state that cplat needs reads as kind hold, notified through the dispatcher's notify state and routed like stuck unless notify.yaml sets hold

## Consequences

<!-- what becomes easier or harder, what a later change must keep -->
