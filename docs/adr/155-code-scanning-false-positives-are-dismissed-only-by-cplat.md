# ADR-155: Code scanning false positives are dismissed only by cplat

**Status:** Proposed (2026-12-11)

## Context

Unattended runs stalled on red code-scanning checks that were false positives (the W49 stalls). ADR-144 says only the person overrules a refused gate, so the run escalated each time although the verdict was already decided in spec 241.

## Decision

An unattended land may dismiss a code-scanning alert only through cplat, under the fixed conditions of spec 241, recorded in the PR body and the run record and reopenable.

The conditions are those of AC-241.5, the list of dismissable rules (A3), the cap (A6) and all-or-nothing dismissal (A5). The run allowlist refuses `gh api *code-scanning*` (AC-241.9), so the model cannot dismiss. This narrows ADR-144: the verdict is the user's, fixed in the spec, applied by code (the ADR-034 pattern).

## Consequences

A security gate is lifted without a person, but bounded and undoable (`cplat component ship reopen-alert`). The list is the platform's and changes only by spec.
