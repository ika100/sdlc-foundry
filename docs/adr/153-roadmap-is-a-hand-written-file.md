# ADR-153: Roadmap is a hand written file

**Status:** Proposed (2026-12-11)

## Context

A repo's specs need goals above them and an order between them. A roadmap that tooling generates or rewrites stops being the person's plan, and several readers (spec check, the view, the dispatcher, `cplat next`) must agree on what an item is.

## Decision

A repo's goals live in a hand-written docs/roadmap.md (Now, Next, Later, Done); specs name an item in their roadmap field; nothing generates or rewrites the file

## Consequences

- The person owns the file and moves items between groups; the platform only reads it.
- One module (`scripts/cplat/roadmap.py`) parses it, so all readers agree.
- A spec's `roadmap` key is checked against the file's items; a wrong value fails `cplat spec check`.
- A later change must not write to the file or derive its content from specs.
