---
spec_id: 234-unattended-runs-settle-guard-tests-and
title: Unattended runs settle guard tests and missing dependencies and record why they stop
status: done
priority: P1
shape: platform
tracks: [1261]
---

# 234 — Unattended runs settle guard tests and missing dependencies and record why they stop

## Problem

Unattended ships stop far more often than the spec 131 targets allow. In the 14 days to 2026-12-06, 37 of 89 unattended ships ended done (41.6 %, target at least 70 %), and USD 113.85 of 197.01 (57.8 %, target under 20 %) went into escalated or failed runs. Spec 230 handles frozen tests that contradict the design or each other. Three other recurring classes remain. First, the red check (AC-205.6) refuses tests of a criterion that keeps existing behaviour, because such tests pass before the feature exists. `red_scope` (AC-205.8) helps only amended specs, so journey 36 and a run on 2026-12-06 escalated on tests that "guard the unchanged 404". Second, red tests that error on a missing dependency (a fixture in journey 28, `testcontainers` in journey 34, `pg_ctl` in journey 36) were each fixed with a narrower plan rule (#956, #1221, #1254), so the next variant escalates again. Third, 56 of 58 escalated `headless` records (about USD 121) have an empty `escalation` although their child `ship` record has one, so the retro cannot class most of the wasted spend, and its top reasons include noise like "the fix run ended without a pull request: finished".

## Stories

As someone shipping unattended, I want a criterion that keeps existing behaviour to be marked as a guard, with its tests expected to pass at red time, so that a run never stops because a regression test already passes.

As someone shipping unattended, I want a red test that errors on a missing package, fixture or tool to trigger one dependency task before the build escalates, so that each new kind of missing dependency does not need its own plan rule.

As the platform maintainer reading the retro, I want each escalated `headless` record to carry its child run's cause and a reason without noise, so that the cause table accounts for the spend.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat`, the build command and the run store).

## Acceptance criteria

Criteria that keep existing behaviour (guards).

- **AC-234.1** Given a spec criterion whose line ends with the marker `(guard)` (alone, or together with `(smoke)` in either order) and a test that traces only to guard criteria, when the red check of AC-205.6 or AC-205.8 runs (`cplat quiet test-fast --red`), then a passing test prints `passes (guard: <criterion>)` and counts toward exit 0. A test that does not pass prints its class and exception line as in AC-205.5, is sent back to the tester like a `test error`, and counts toward the 2 tester rounds of AC-205.6. A test that also traces to a criterion without the marker is judged by that criterion and must be `missing behaviour`. This applies to a spec built for the first time as well as to an amended one.
- **AC-234.2** Given a spec built for the first time whose red check still reports a test as `passes` after the 2 tester rounds of AC-205.6, and that test traces to a criterion without the `(guard)` marker, when the build escalates, then the reason names the test and the criterion and ends with `if <criterion> keeps existing behaviour, mark it (guard) in the spec`.

Red tests that error on a missing dependency.

- **AC-234.3** Given red tests in a pytest repo, when the red check runs and a test errors because a dependency is missing, then its line reads `test error (missing dependency: <kind> <name>)` with `<kind>` one of `package` (an `ImportError` or `ModuleNotFoundError` whose top-level package cannot be found at all, the case AC-205.5 already reports as `<pkg> is not installed`), `fixture` (a fixture lookup error for a fixture name that no test file, `conftest.py` or installed plugin of the repo defines) or `executable` (a program not found when a test, fixture or the code it calls starts it, whatever frame raised the error). The line is printed this way even when the error is raised in non-test code.
- **AC-234.4** Given a red check of build Phase 1 that reports at least one `missing dependency` line, when the build handles it, then those tests are not sent to the tester and use none of its 2 rounds. Instead the build adds one task to the plan that holds only dependency files (the kind the plan check already runs before the acceptance tests), with `covers: []`, `depends_on: []` and every missing name in its description. A coder runs that task, its commit lands on the feature branch, and the red check runs again on the same, unchanged tests. Other `test error` and `passes` lines of the same check go to the tester as in AC-205.6.
- **AC-234.5** Given the red check that runs again after the dependency task of AC-234.4, when it still reports a `missing dependency` line, or the coder changed no dependency file, then the build escalates with cause `environment` before any other coder runs. The reason reads `missing dependency after one dependency task: <kind> <name>[, …]` and names each test. The dependency task runs at most once per build, and no new plan check rule is added for the dependency.

Why a headless run stopped.

- **AC-234.6** Given a `cplat headless` invocation that ends `escalated`, when its `headless` record is written, then its `escalation` holds the reason and cause of the last escalated child run it drove (by end time), with the cause chosen as for that child (AC-087.16). Without an escalated child, the cause is `unknown` and the reason is the headless stop reason. `cplat platform runs report` (text and `--json`) reads a `headless` record that is already stored with an empty `escalation` the same way, from its child records named by `run_id`, so the cause table and top reasons count the spend from before the release. Stored records stay unchanged.
- **AC-234.7** Given an escalation reason whose whole text, or whose part after the last `: `, is noise, when it is recorded or counted in the report's top reasons, then the noise is dropped: "the fix run ended without a pull request: finished" becomes "the fix run ended without a pull request". A reason that is noise in full is replaced by the child run's reason, or by `no message` when there is none. Noise is either a bare status word (`done`, `finished`, `complete`, `completed`, `ok`, `success`, `escalated`, `failed`, `error`, `stopped`, case ignored, surrounding punctuation and quotes ignored) or a JSON fragment (text that starts with `{`, `[` or `"` or ends with `}` or `]`). A secret in a reason is still redacted as in AC-087.10.
- **AC-234.8** Given `cplat platform runs report` over a window holding escalated `headless` records with known cost, then it prints the share of that cost whose effective cause (AC-234.6) is not `unknown` as `classified escalated headless spend: <x> %` (key `classified_spend_share` in `--json`, `null` when there is no such cost). Over the first 14 days after the release that ships this spec, that share is at least 95 %. No unattended ship escalates on a passing test of a `(guard)` criterion. Compared with the 14 days to 2026-12-06 (41.6 % done, 57.8 % of spend in escalated or failed runs), the done share of unattended ships is higher and the escalated or failed spend share is lower.

## Non-goals

- Frozen tests that contradict the design or each other, and test-diff accepting added tests: spec 230.
- Mechanical red-check classification for runners other than pytest (AC-205 A3 stays). Go, Surefire and Vitest repos get no `missing dependency` lines and no dependency task.
- Removing or rewording the existing dependency-task plan rule (#1218, #1221, #1254). It still prevents most cases before the build. This spec adds no further plan rule for new variants.
- Rewriting records already in the run store. Old `headless` records are filled at report time only.
- Detecting guard criteria without the marker, for example by guessing from tests that pass at red time.
- Changing the escalation causes themselves (`decision`, `environment`, `code`, `platform`, `unknown`) or how a child ship chooses its cause.

## Assumptions

- **A1** A criterion declares that it keeps existing behaviour with a trailing `(guard)` marker, written like `(smoke)` (other option: a separate "Guards" list in the spec; affects AC-234.1, AC-234.2, AC-234.8).
- **A2** A guard test that fails at red time goes back to the tester like a test error, because the existing code is the reference for that behaviour. It is not escalated at once as a `regression`, unlike the unchanged tests of an amended spec in AC-205.8 (other option: escalate with cause `code` as a regression; affects AC-234.1).
- **A3** A test that traces to both a guard and a non-guard criterion is judged as missing behaviour (other option: as a guard; affects AC-234.1).
- **A4** For an unmarked criterion whose tests keep passing, the build still escalates after the 2 tester rounds, but the reason names the `(guard)` fix. The build never adds the marker itself, because the spec is the user's contract (other option: the build marks the criterion and records it in the PR; affects AC-234.2).
- **A5** A missing dependency stays in the `test error` class, with a `(missing dependency: …)` suffix, so the exit codes and classes of AC-205.5 keep their meaning (other option: a fourth class `missing dependency`; affects AC-234.3).
- **A6** A missing fixture counts as a missing dependency only when nothing in the repo or its installed plugins defines it. The dependency task may change dependency files only, so a fixture that only a test file could define still escalates after the one task (other option: send a missing fixture to the tester instead; affects AC-234.3, AC-234.4, AC-234.5).
- **A7** One dependency task per build, then escalation with cause `environment` (other option: up to 2 dependency tasks; cause `code`; affects AC-234.4, AC-234.5).
- **A8** The headless record takes the last escalated child's escalation, by end time, because that child ended the invocation (other option: the costliest child; affects AC-234.6).
- **A9** The noise words and the JSON-fragment rule are a fixed list in the criterion, applied when a reason is recorded and again when the report counts it, so older records are cleaned too (other option: clean at record time only; affects AC-234.7).
- **A10** The success measure uses the 14 days after the release, as the issue does, instead of AC-131.18's 7 days (other option: 7 days; affects AC-234.8).
- Decided by the user (2026-12-07, stop of spec-234.1): PR #1275: CodeQL alert py/clear-text-storage-sensitive-data at scripts/cplat/runs.py:148 (_atomic_write) stays red after dropping the rule key from _hand_to_parent; needs a decision: dismiss the alert as false positive or restructure the parent-record write (AC-234.6)
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at a58b6111, 4 commits behind origin/main: fixes merged since are not in this run. Answer: "Redact, then dismiss: in _hand_to_parent store feedback.redact(esc['reason']) (redact before the parent's active record is written, with a test for it). If CodeQL still flags py/clear-text-storage-sensitive-data at runs.py _atomic_write, the source is the test fixture SECRET (AC-234.7 redaction test): that alert gets dismissed as 'used in tests' by the coordinator; do not restructure the parent-record write."

## Notes for the architect

- AC-234.1 to AC-234.5 narrow AC-205.5 and AC-205.6 (a missing executable raised in non-test code is no longer `missing behaviour`; guard tests and missing-dependency tests are not sent to the tester as AC-205.6 says) without superseding them, as AC-205.8 and specs 160, 165 and 179 narrowed earlier criteria.
- The product-manager prompt and the spec format reference should explain `(guard)` next to `(smoke)` (spec 168 register entry).
- The dispatcher's fix and draft units build their reason from the session's last words. That is where "…: finished" comes from.

## Open questions

None.

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P1 given by you
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-06 done
- 2026-12-07 answer to the stop of spec-234.1 approved by the user: "Redact, then dismiss: in _hand_to_parent store feedback.redact(esc['reason']) (redact before the parent's active record is written, with a test for it). If CodeQL still flags py/clear-text-storage-sensitive-data at runs.py _atomic_write, the source is the test fixture SECRET (AC-234.7 redaction test): that alert gets dismissed as 'used in tests' by the coordinator; do not restructure the parent-record write."
