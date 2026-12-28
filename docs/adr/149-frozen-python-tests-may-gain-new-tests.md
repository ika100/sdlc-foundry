# ADR-149: Frozen Python tests may gain new tests

**Status:** Accepted (2026-12-07, spec 230)

## Context

[ADR-121](121-red-tests-fail-for-the-missing-behaviour-before-they-freeze.md) freezes the acceptance tests, and
`cplat spec test-diff` refuses any change to a frozen file unless a record approves it. Builds averaged 0.81 refused
test diffs per run, many of them only because a coder added a new test (with a helper) to a frozen file, which weakens
nothing.

## Decision

`cplat spec test-diff` accepts, without a record, a frozen Python test file that only gains new criterion-tagged tests and new non-autouse helpers

The judgement is by subtraction: the definitions the file adds are checked (new names, at least one test naming an
active criterion, no autouse fixture, no skip or xfail), their lines are removed, and the remainder must equal the
frozen file, or differ only by the neutral changes of spec 205. Every other case keeps its previous refusal. In the
fallback selection a new test file with a test naming an active criterion also passes. See the design of spec 230,
Contract 3.

## Consequences

- Nothing is written to `cplat-test-approvals.json`; the PR lists nothing for these files.
- Python only: other languages keep `--tighten` and approvals.
- Changing or deleting a frozen test, or any other module-level statement, is still refused.
