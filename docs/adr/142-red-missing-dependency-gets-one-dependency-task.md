# ADR-142: Red missing dependency gets one dependency task

**Status:** Proposed (2026-12-06)

## Context

Issues #956, #1221 and #1254 each added a narrower plan rule for one kind of missing dependency, and the next variant escalated again.

## Decision

A red test that errors on a missing package, fixture or executable gets one dependency task, then escalates as environment. The pytest red check names the missing dependency. The build adds one task that holds only dependency files and reruns the unchanged tests. If anything is still missing, it escalates with cause `environment`. No further plan rule is added per variant.

## Consequences

This covers pytest repos only; other runners keep AC-205 A3. A fixture that only a test file could define escalates after the one task.
