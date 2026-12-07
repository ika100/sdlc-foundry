# ADR-144: The coordinator diagnoses in a subagent

**Status:** Proposed (2026-12-07)

## Context

In journey 36 the coordinator sessions used 24.6 of 43.2 M tokens. The release step alone took 149 calls, because the coordinator
investigated each red or unexplained `cplat` result itself, and every investigation stayed in its context for the rest of the
run (#1242, #1264). ADR-082 moved work out of the coordinator into agents; diagnosis is the largest piece that stayed.

## Decision

A coordinator hands a failed cplat step to one read-only Sonnet diagnose agent and acts on its verdict. The trigger is `RED:`,
`NO RUN:`, `ESCALATED:` or output the prompt does not describe. The agent (`shared:diagnose`) gets the command line, its output
and the repo path, and replies in at most 15 lines with `verdict:`, `fix:` and `evidence`. A `false alarm` never passes a gate
that `cplat` refused: only the person overrules it.

## Consequences

The coordinator's context grows by at most 15 lines per failure instead of an investigation. Each coordinator prompt carries one
more rule sentence, registered with source #1264.

**Kill rule:** the first journey measured with journey 36's sentences (`cplat platform runs journey measure`) must show the
coordinator sessions at 18.4 M tokens or less (a 25 % cut from 24.6 M). If not, the diagnosis rule is retired through the register
in the next release.
