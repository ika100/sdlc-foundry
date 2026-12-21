---
spec_id: 267-a-build-acts-on-mutation-survivors
title: The mutation check runs on platform code too
status: done
priority: P1
shape: platform
---

# 267 — The mutation check runs on platform code too

## Problem

`cplat spec mutate` (spec 152) reports how many small faults in the changed code the acceptance tests catch, but in this repo it never runs: 70 of 72 verification.md files say "Skipped: no mutation check for shape platform yet", although the platform's own code is what every downstream build relies on. So nobody knows how many survivors a typical platform build has. Acting on survivors (a tighten round for the tester, an equivalence call by the reviewer) is only worth building if there are survivors to act on; this spec produces that measurement, and a later spec decides from it.

## Stories

As a platform maintainer, I want the mutation check to run on the platform's own CLI code, so that the platform's tests are measured like a component's.

As the person deciding whether builds should act on survivors, I want each platform build to report its mutation score and survivors in its verification, so that I can read the survivors of a handful of builds and decide from data.

## Acceptance criteria

- **AC-267.1** Given this repo (shape `platform`) on a feature branch that changed lines of `scripts/cplat/**/*.py`, when `cplat spec mutate <id> [--base REF] [--max N]` runs, then it mutates only those changed lines with the mutation kinds of AC-152.1, within the same limits (at most N mutants, default 20; wall-clock budget default 90 s), runs the tests that name the spec's criteria once per mutant, restores the source after each mutant, and reports mutants, caught, score and every survivor as `file:line mutation`, instead of "Skipped: no mutation check for shape platform yet".
- **AC-267.2** Given a platform spec whose branch changed no line of `scripts/cplat/**/*.py` (for example a prompt- or docs-only change), when the check runs, then it is reported as skipped with the reason that no source line changed, and the build continues.
- **AC-267.3** Given `/component:build`, when Phase 4's reviewer finished, then the mutation check's result is written to the `## Mutation check (report only)` section of verification.md before it is committed, and nothing stops on it: neither the build nor the PR fails on its score; a shape other than service-python, library-python and platform, a spec without criterion-named tests, or no changed source line is reported as skipped, and tests that fail before any mutation are reported as a setup error. (replaces AC-152.3)
- ~~**AC-267.4**~~ withdrawn 2026-12-21: the tester tighten round on survivors moved out of this spec; a later spec decides it from the measured survivors.
- ~~**AC-267.5**~~ withdrawn 2026-12-21: the reviewer's equivalence call moved out with the tighten round.
- ~~**AC-267.6**~~ withdrawn 2026-12-21: per-survivor outcomes and the score after tightening moved out with the tighten round.
- ~~**AC-267.7**~~ withdrawn 2026-12-21: the shared budget for a second run on survivors moved out with the tighten round.

## Non-goals

- No acting on survivors: no tighten round for the tester, no equivalence call by the reviewer, no second run on survivors. A later spec decides this from the survivors that platform builds report.
- No gate: no score threshold fails a build or a PR; a threshold needs the survivor data this spec produces.
- No other languages (Go, Java, TypeScript, .NET).
- No mutation of platform code outside `scripts/cplat/**/*.py` (plugins, templates, other scripts) and no mutation of test files.
- No command that collects the mutation results across specs (see A9).

## Assumptions

- ~~**A1** The first run and the survivor re-run share the one wall-clock budget of the check; survivors left unchecked for time are reported as still alive (not re-checked) (other option: the re-run gets its own full 90 s budget; affects AC-267.7).~~ Revised 2026-12-21: withdrawn with AC-267.7; no re-run in this spec.
- ~~**A2** A survivor marked equivalent without a one-line reason counts as not equivalent and goes to the tighten round (other option: the build asks the reviewer again; affects AC-267.5).~~ Revised 2026-12-21: withdrawn with AC-267.5.
- ~~**A3** A tightened test that fails on the unmutated code is reverted and its survivor reported still alive, since only one tighten round is allowed (other option: one fix-back to the tester; affects AC-267.4).~~ Revised 2026-12-21: withdrawn with AC-267.4.
- **A4** A platform branch that changed no `scripts/cplat/**/*.py` line is skipped with the existing "no changed source line" reason (other option: also mutate `scripts/*.py`; affects AC-267.2).
- ~~**A5** The verification section keeps its heading `## Mutation check (report only)` and shows both scores, first run and after tightening (other option: only the final score; affects AC-267.6).~~ Revised 2026-12-21: the heading stays (AC-267.3); one score only, as there is no tightening.
- ~~**A6** At most one tighten round per build; a survivor still alive after it is reported, never retried (affects AC-267.4, AC-267.7) (decided in explore).~~ Revised 2026-12-21: no tighten round in this spec (user: measurement first).
- ~~**A7** The score never fails the build or the PR; a frozen acceptance test is tightened only through the existing tighten path, never edited by a coder (affects AC-267.3, AC-267.4) (decided in explore).~~ Revised 2026-12-21: the score never fails the build or the PR (AC-267.3); the part about tightening is withdrawn with AC-267.4.
- ~~**A8** The extra time stays inside the check's existing wall-clock budget plus one tester round; a build with no survivor costs nothing more than today (affects AC-267.7) (decided in explore).~~ Revised 2026-12-21: the check stays within its existing wall-clock budget (AC-267.1); no tester round.
- **A9** Reading the measurement across builds needs no new command: each spec's verification.md carries the result under the fixed heading `## Mutation check (report only)` with survivors as `file:line mutation`, so a reader searches `docs/specs/*/verification.md` for that heading (other option: one command that lists the mutation score and survivors of all specs; affects AC-267.3).

## Notes for the architect

- Source of the idea: the comparison with DeadInternetStudios/100x-engineer-skill (`100x verify mutate`: every survivor is read and closed; only a reader can tell a gap from an equivalent edit). This spec only measures; the reading-and-closing part waits for the data.
- Today the check is started in the background before the reviewer and written after it; that order can stay, since nothing in this spec needs the survivors before the review.
- A changelog fragment and plugin version bumps are needed.

## Open questions

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 amended (user: measurement first): retitled; AC-267.4 to AC-267.7 withdrawn, AC-267.3 reduced to report only; A1–A3, A5–A8 struck; A9 added; tighten round made a non-goal
- 2026-12-21 approved
- 2026-12-21 building
- 2026-12-21 done
