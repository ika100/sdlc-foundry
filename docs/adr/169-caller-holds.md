# ADR-169: Caller holds

**Status:** Proposed (2026-12-21)

## Context

A person or a tool sometimes needs the dispatcher to leave one item alone, and to be told that it was left. Only the dispatcher's own `stuck` state existed, so a hold set by a caller was invisible to `cplat needs` and never notified.

## Decision

Any caller holds a dispatcher item with cplat dispatch hold; the hold is steering state that cplat needs reads as kind hold, notified through the dispatcher's notify state and routed like stuck unless notify.yaml sets hold

## Consequences

A hold now reaches the person through the same channel as a stuck item, and `notify.yaml` can route it separately. The dispatcher notifies seven kinds instead of six, and a later change to the kinds must keep `hold` in the list. A hold is steering state, so removing it is the caller's action, never the dispatcher's.
