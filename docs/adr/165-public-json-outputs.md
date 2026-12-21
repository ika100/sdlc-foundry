# ADR-165: Public json outputs

**Status:** Proposed (2026-12-21)

## Context

Tools such as watchers and dashboards read the JSON of `cplat next`, `needs`, `dispatch status`, `dispatch plan`, `dispatch report` and `runs`. Nothing said which fields they may rely on, so a producer change could break them silently and no test noticed.

## Decision

Six cplat --json outputs are public; docs/JSON-OUTPUTS.md is their schema, checked against the outputs and against the latest release's page

## Consequences

Consumers can pin a release and rely on the listed fields. Producers may add fields freely, but removing, renaming or retyping a field needs a `schema` bump and a changelog entry. A new field needs a row on the page, or the contract test fails. Every other `--json` output stays internal.
