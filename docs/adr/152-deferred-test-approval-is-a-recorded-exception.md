# ADR-152: Deferred test approval is a recorded exception

**Status:** Proposed (2026-12-09)

## Context

Frozen acceptance tests (hard rule `acceptance-tests-fixed`) can only be changed with the user's approval. An unattended run that finds a defective frozen test had to escalate and stop, although the fix is often mechanical. Spec 239 narrows the rule to a recorded, checkable exception.

## Decision

An unattended run may record a frozen acceptance-test change as a deferred approval when code finds every test, criterion id and assertion kept (or an answer named the file); the user confirms or reverts it later

## Consequences

Unattended runs go on after a mechanical test fix; code (not a model) judges the change by two fixed rules and records the rule used. Every entry sits in a machine-local ledger and the PR body until the user confirms or reverts it. Later changes must keep the refusals (removed test, changed criterion ids, added skip, fewer assertions) and must never let `--approve` work unattended.

## Amendment (spec 275, 2026-12-29)

A one-to-one retag of criterion ids is a deferred approval when a spec on the default branch records it or the person's answer settles it. A Changelog answer counts only from the default branch or a `cplat dispatch answer` commit. Merged, dropped or added ids stay refused.

## Amendment (spec 296, 2026-12-31)

A person-only frozen-test change is approved by the person's `approve` answer through `cplat dispatch answer`, from their own session. The answer is bound to the file and the sha256 of the content shown, it is trusted by spec 275's answer-commit rule and it is recorded as approved by the user. An unattended session's or a resume's answer never counts. A `reject:` answer is not asked again for the same content.
