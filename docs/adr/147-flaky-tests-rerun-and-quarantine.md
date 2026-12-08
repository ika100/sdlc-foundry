# ADR-147: Flaky tests rerun and quarantine

**Status:** Proposed (2026-12-07)

## Context

Platform tests that depend on timing fail on a loaded runner and pass alone. Each such failure turns a PR red, costs a rerun by hand and leaves no record. Spec 238 asks for the failure to be recorded and for a known flaky test not to block merges.

## Decision

The platform CI reruns up to 5 failed tests once in the shard, files a test that passes on the rerun as a flaky issue, and quarantines it while that issue is open

## Consequences

- A flaky test passes the PR on its rerun and becomes a `flaky` issue (spec 088 dedupe and cap rules); while the issue is open the test runs in a separate, always-green job.
- `ci` needs `issues: write` in the cover job only; filing never decides `ci-success`.
- One plan file per run (quarantine list and durations) keeps the shards consistent.
- Later changes must keep the rerun limit (5), the green quarantine job and `cplat pr wait` unchanged. Details: `docs/specs/238-flaky-platform-tests-are-recorded-and/design.md`.
