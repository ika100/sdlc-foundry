---
spec_id: 231-contract-checks-accept-framework-native
title: Contract checks accept framework-native 422 shape
status: done
priority: P1
shape: platform
tracks: [1046]
---

# 231 — Contract checks accept framework-native 422 shape

## Problem

Spec 110 made the API and web repos of a product prove they follow the plan's `## Contract`, but its checks demand an error layout the frameworks do not produce and a front-end behaviour that contradicts a common web-spec decision. The provider check accepts a rejection only when each error entry carries the contract's rule id (for example `rule: title-max`); a FastAPI service answers its own validation errors with `422 {"detail": [{"loc": ["body", "title"], "msg": "...", "type": "string_too_long"}]}`, which names the field and a framework code but never the plan's rule id, so the team must replace the framework's error handler only to satisfy the check. The consumer check expects the provider's message at the field, so a web spec that shows its own fixed messages can never pass, and `plan-check` refuses such a plan outright (#985). The weekly retro 2026-W47 (#1046) counted four runs in two product repos stopped and one platform escalation on exactly this, each needing a person to decide which side changes. The contract should state the error shape once, in the provider's native form, and say per web repo whether it shows the provider's message or its own.

## Stories

As a product planner, I want to write the provider framework's own error response into `### Errors`, so that the API repo passes its contract check without a custom error handler.

As a web developer, I want my spec to keep fixed, hand-written error messages, so that the contract check proves the message lands at the right field without forcing the API's wording on my users.

As a developer of a repo built under an existing contract, I want my contract unchanged and my checks to behave as before, so that this fix costs me nothing.

## Acceptance criteria

- **AC-231.1** Given a product plan's `### Errors` block, when `plan-check` runs, then it requires the status code (400 to 599), `body.field`, `body.message` and `unlisted.message`, and treats `body.rule` as optional; a rule may state its own `code:` (the value the provider puts under `body.rule` for that rule), and a rule with `code:` while the block has no `body.rule` is refused, naming the rule; a rule whose violation has no stated status code is still refused, naming the rule. (replaces AC-110.2)
- **AC-231.2** Given a `service-python` repo that provides a rule, when its contract check runs, then for each rule it sends, from the copy, the boundary values (at the limit, just past it, every allowed value, one value outside the set) and counts a rejection as matching when the status equals the rule's status, one error entry names the rule's field (the field itself or a path ending in it, such as `["body", "title"]`), its message is a non-empty text and, only when the block states `body.rule`, its rule entry equals the rule's `code:` or, without a `code:`, the rule id; any difference fails the check naming the rule id, the field, the expected and the actual result. (replaces AC-110.5)
- **AC-231.3** Given a contract whose `### Errors` reads `status: 422`, `body: {list: detail, field: loc, rule: type, message: msg}` with codes `string_too_long` (max length), `string_too_short` (min length), `missing` (required), `literal_error` (allowed values), `greater_than_equal` (min value) and `less_than_equal` (max value), when the provider check runs against a FastAPI service that enforces the rules through its request model alone, with the framework's default error handler, then every case passes.
- **AC-231.4** Given a `web-nextjs` repo that consumes a rule, when its contract check feeds the contract's error response for that rule, then with `shown: provider` (the default) it passes only when the provider's message appears at the rule's field, and with `shown: fixed` stated for this repo in `### Errors` it passes when any non-empty message appears at the rule's field; in both modes a message only at form level, at another field or none fails the check naming the rule id, the field, the expected and the actual result, and an answer with a status code the contract does not list must still show `unlisted.message` at form level and no field message. (replaces AC-110.7)
- **AC-231.5** Given a plan in which a `web-nextjs` consumer's spec, plan section or criteria say it shows its own fixed messages instead of the provider's, when `plan-check` runs, then it passes when `### Errors` states `shown: fixed` for that repo, and otherwise refuses naming the repo, the clause and both ways out: show the provider's message at the field, or state `shown: fixed` for the repo.
- **AC-231.6** Given a plan with rule codes or `shown: fixed`, when `/component:spec --from-plan <plan> <repo-id>` writes a repo's copy and when the gitops-app pin check of AC-110.9 compares a pinned copy, then the copy carries the codes of its rules and the repo's `shown` mode, and a pinned copy whose code or `shown` mode differs from the plan fails the pin check naming the service, the rule id (or `errors` for the mode) and both values.
- **AC-231.7** Given a repo copy written before this spec (`body.rule` set, no codes, no `shown`), when its provider or consumer check runs, then it passes and fails on exactly the cases it did before this change.
- **AC-231.8** Given the planner agent text and the plan format docs, when they describe `### Errors`, then they show the FastAPI-native block of AC-231.3 as the example for a `service-python` provider, say that `body.rule` and `code:` are optional, and show `shown: fixed` for a web repo that keeps its own messages.

## Non-goals

- Provider contract checks for shapes other than `service-python` (still the follow-up spec 110 named).
- A built-in table of framework error codes: the plan states each rule's code.
- Checking the exact wording of a web repo's fixed messages; the check proves only where a message lands.
- Changing the unlisted-response, timeout or rule-kind parts of the contract.
- Changing existing product plans or repos; a product adopts the new keys by rerunning `--from-plan`.

## Assumptions

- **A1** The provider's framework code is stated per rule as `code:`, matched only when `body.rule` is set (other option: a platform-owned per-kind code table for FastAPI; affects AC-231.1, AC-231.2, AC-231.3).
- **A2** With `body.rule` omitted, a rejection matches on status, field and a non-empty message alone (other option: `body.rule` stays mandatory; affects AC-231.1, AC-231.2).
- **A3** `shown` is set per consuming web repo in `### Errors` (values `provider`, default, and `fixed`), not per rule (other option: per rule; affects AC-231.4, AC-231.5, AC-231.6).
- **A4** With `shown: fixed`, any non-empty message at the field passes; the fixed texts are not written into the contract (other option: the contract lists each fixed text and the check compares it; affects AC-231.4).
- **A5** The FastAPI codes in AC-231.3 are those of the Pydantic version the `service-python` template pins today (other option: a range of versions; affects AC-231.3).
- **A6** AC-110.2, AC-110.5 and AC-110.7 are superseded by AC-231.1, AC-231.2 and AC-231.4; the rest of spec 110 stays active (other option: amend spec 110 in place; affects AC-231.1, AC-231.2, AC-231.4).
- Decided by the user (2026-12-07, stop of spec-231.1): devbox run ci red on this host: template lint of service-python cannot spawn ruff (not in root devbox env; ruff is only an optional dev extra of the template). Spec 231 tests pass (96/96); full test-fast times out under load ~12. Needs ruff on PATH or CI on a runner, then rerun verification unit. Answer: "Verify in CI: local devbox run ci is red only because ruff (an optional dev extra of the service-python template) is not on this host's PATH. Do not block on local CI: open/update the PR and accept the runner's full CI result as the CI evidence, then rerun the verification unit. No devbox.json change in this spec."
- Decided by the user (2026-12-08, stop of spec-231.2): Extend the expected top-level lists in test_185_timeout.py and test_test_tools_127.py with fastapi and httpx (fastapi>=0.115 as written)? Answer: "Approved by the user (2026-12-08): change test_185_timeout.py and test_test_tools_127.py so their top-level package lists include fastapi and httpx (needed by AC-231.3), then continue the build."
- Decided by the user (2026-12-08, stop of spec-231.2): Keep spec 231 verification running afterwards? Answer: "Yes, keep verification running afterwards."
- Decided by the user (2026-12-08, stop of spec-231.3): May the two package-list tests (AC-185.2, AC-127.4) be changed to include fastapi and httpx? Answer: "Done in the person's session: test_185_timeout.py and test_test_tools_127.py now list fastapi and httpx (approved by the user 2026-12-08, recorded with spec test-diff --approve, commit 8717d1d5). Rerun the verification unit; the earlier test-fast timeouts were machine load."
- Decided by the user (2026-12-08, stop of spec-231.3): Alternatively keep requirements-test.in untouched and have the provider test skip/importorskip fastapi? Answer: "No: keep fastapi and httpx in requirements-test.in; the provider test must run in CI (the user already chose the changed lists)."
- Decided by the user (2026-12-08, stop of spec-231.3): May the two package-list tests (AC-185.2, AC-127.4) be changed to include fastapi and httpx? Answer: "Yes: update test_185_timeout.py::test_requirements_test_in_lists_exactly_the_five_top_level_packages and test_test_tools_127.py::test_requirements_test_in_lists_the_four_top_level_packages to the new list with fastapi and httpx. This follows from the approved decision to add both packages (the user approved it on 2026-12-08)."
- Decided by the user (2026-12-09, stop of spec-231.4): PR #1359 is red only because plugins/system/agents/planner.md lacks the '# optional' mark on the 'code: string_too_long' line (test_231_prompts.py:67). The fix is in the working tree but cannot be committed: a stale empty index.lock (from 17:12) at /Users/eike/Dev/sdlc-foundry/.git/worktrees/sdlc-foundry-spec-231/index.lock blocks git, and removing it was refused. Remove the lock, then commit and run 'cplat component ship pr' and 'cplat component ship land'.
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 796eebc7, 2 commits behind origin/main: fixes merged since are not in this run. Answer: "Removed the stale empty index.lock (no git process held it). Commit the planner.md '# optional' mark, then run 'cplat component ship pr' and 'cplat component ship land'."

## Open questions

None.

## Changelog

- 2026-12-03 created
- 2026-12-03 priority P1 proposed: P1: normal bug or feature
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-07 answer to the stop of spec-231.1 approved by the user: "Verify in CI: local devbox run ci is red only because ruff (an optional dev extra of the service-python template) is not on this host's PATH. Do not block on local CI: open/update the PR and accept the runner's full CI result as the CI evidence, then rerun the verification unit. No devbox.json change in this spec."
- 2026-12-08 answer to the stop of spec-231.2 approved by the user: "Approved by the user (2026-12-08): change test_185_timeout.py and test_test_tools_127.py so their top-level package lists include fastapi and httpx (needed by AC-231.3), then continue the build."
- 2026-12-08 answer to the stop of spec-231.2 approved by the user: "Yes, keep verification running afterwards."
- 2026-12-08 answer to the stop of spec-231.3 approved by the user: "Done in the person's session: test_185_timeout.py and test_test_tools_127.py now list fastapi and httpx (approved by the user 2026-12-08, recorded with spec test-diff --approve, commit 8717d1d5). Rerun the verification unit; the earlier test-fast timeouts were machine load."
- 2026-12-08 answer to the stop of spec-231.3 approved by the user: "No: keep fastapi and httpx in requirements-test.in; the provider test must run in CI (the user already chose the changed lists)."
- 2026-12-08 answer to the stop of spec-231.3 approved by the user: "Yes: update test_185_timeout.py::test_requirements_test_in_lists_exactly_the_five_top_level_packages and test_test_tools_127.py::test_requirements_test_in_lists_the_four_top_level_packages to the new list with fastapi and httpx. This follows from the approved decision to add both packages (the user approved it on 2026-12-08)."
- 2026-12-09 done
- 2026-12-09 answer to the stop of spec-231.4 approved by the user: "Removed the stale empty index.lock (no git process held it). Commit the planner.md '# optional' mark, then run 'cplat component ship pr' and 'cplat component ship land'."
