# ADR-180: Outside text reaches agents only fenced

**Status:** Proposed (2026-12-28)

## Context

Issue text, CI log excerpts and similar outside text can carry planted instructions. Agents that read it unfenced may follow them (spec 284).

## Decision

Outside text reaches agents only through the shared fence, and the injection benchmark gates changes to it

## Consequences

Every path that hands outside text to an agent goes through the shared fence (`untrusted.py`) and the `shared:untrusted-text` skill. A change to the fence must pass the injection benchmark. One-line questions to a person (`cplat next`) stay unfenced.
