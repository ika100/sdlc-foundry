---
spec_id: 267-a-build-acts-on-mutation-survivors
title: A build acts on mutation survivors, platform code too
status: draft
priority: P1
shape: platform
---

# 267 — A build acts on mutation survivors, platform code too

## Problem

`cplat spec mutate` (spec 152) reports how many small faults in the changed code the acceptance tests catch. Nobody acts on it: a survivor is listed in verification.md and the build moves on, so a test that would not notice wrong code passes every gate. In this repo the check never runs at all: 70 of 72 verification.md files say "Skipped: no mutation check for shape platform yet", although the platform's own code is what every downstream build relies on. Only a reader can tell a real test gap from an edit that changes nothing observable, so each survivor needs one look and, when it is a gap, one tightened test.

## Stories

As someone relying on a build's acceptance tests, I want every mutation survivor to be either caught by a tightened test, explained as equivalent, or reported as still alive, so that "all criteria have passing tests" means the tests would notice wrong code.

As a platform maintainer, I want the mutation check to run on the platform's own CLI code, so that the platform's tests are measured like a component's.

## Acceptance criteria

- **AC-267.1** Given this repo (shape `platform`) on a feature branch that changed lines of `scripts/cplat/**/*.py`, when `cplat spec mutate <id> [--base REF] [--max N]` runs, then it mutates only those changed lines with the mutation kinds of AC-152.1, within the same limits (at most N mutants, default 20; wall-clock budget default 90 s), runs the tests that name the spec's criteria once per mutant, restores the source after each mutant, and reports mutants, caught, score and every survivor as `file:line mutation`, instead of "Skipped: no mutation check for shape platform yet".
- **AC-267.2** Given a platform spec whose branch changed no line of `scripts/cplat/**/*.py` (for example a prompt- or docs-only change), when the check runs, then it is reported as skipped with the reason that no source line changed, and the build continues.
- **AC-267.3** Given `/component:build`, when Phase 4's reviewer finished, then the mutation check's result is collected and written to verification.md before it is committed, and nothing stops on its score or its survivors: neither the build nor the PR fails; a shape other than service-python, library-python and platform, a spec without criterion-named tests, or no changed source line is reported as skipped, and tests that fail before any mutation are reported as a setup error. (replaces AC-152.3)
- **AC-267.4** Given a mutation check with at least one survivor the reviewer did not mark equivalent, when Phase 4 handles it, then the tester gets exactly one tighten round with those survivors and the instruction "Tighten only the tests of the criterion so that they fail on this mutant", a frozen acceptance test is changed only through the existing tighten path and never by a coder, the check then runs once more on those survivors only, and no second tighten round follows whatever that run shows; a tightened test that fails on the unmutated code is reverted and its survivor counts as still alive.
- **AC-267.5** Given a survivor, when the reviewer marks it equivalent (the edit changes nothing a caller can observe) with a one-line reason, then it gets no tighten round, is left out of the second run, and is listed in verification.md with that reason; a survivor marked equivalent without a reason is treated as not equivalent.
- **AC-267.6** Given a build whose mutation check had survivors, when verification.md is written, then its `## Mutation check (report only)` section shows the first-run score and the score after tightening, and lists each survivor as `file:line mutation` followed by exactly one outcome: `caught after tightening`, `equivalent: <reason>` or `still alive`; a second write replaces the section and never duplicates it.
- **AC-267.7** Given the mutation check of one build, when it runs, then the first run and the second run on survivors together stay within the one wall-clock budget (default 90 s), a survivor the second run had no time left for is listed as `still alive (not re-checked: budget)`, and a build whose first run has no survivor gets no tighten round and no second run.

## Non-goals

- No gate: no score threshold fails a build or a PR; a threshold needs the survivor data this spec produces.
- No other languages (Go, Java, TypeScript, .NET).
- No mutation of platform code outside `scripts/cplat/**/*.py` (plugins, templates, other scripts) and no mutation of test files.
- No retry: a survivor still alive after the one tighten round is reported, never sent back.

## Assumptions

- **A1** The first run and the survivor re-run share the one wall-clock budget of the check; survivors left unchecked for time are reported as still alive (not re-checked) (other option: the re-run gets its own full 90 s budget; affects AC-267.7).
- **A2** A survivor marked equivalent without a one-line reason counts as not equivalent and goes to the tighten round (other option: the build asks the reviewer again; affects AC-267.5).
- **A3** A tightened test that fails on the unmutated code is reverted and its survivor reported still alive, since only one tighten round is allowed (other option: one fix-back to the tester; affects AC-267.4).
- **A4** A platform branch that changed no `scripts/cplat/**/*.py` line is skipped with the existing "no changed source line" reason (other option: also mutate `scripts/*.py`; affects AC-267.2).
- **A5** The verification section keeps its heading `## Mutation check (report only)` and shows both scores, first run and after tightening (other option: only the final score; affects AC-267.6).
- **A6** At most one tighten round per build; a survivor still alive after it is reported, never retried (affects AC-267.4, AC-267.7) (decided in explore).
- **A7** The score never fails the build or the PR; a frozen acceptance test is tightened only through the existing tighten path, never edited by a coder (affects AC-267.3, AC-267.4) (decided in explore).
- **A8** The extra time stays inside the check's existing wall-clock budget plus one tester round; a build with no survivor costs nothing more than today (affects AC-267.7) (decided in explore).

## Notes for the architect

- Source of the idea: the comparison with DeadInternetStudios/100x-engineer-skill (`100x verify mutate`: every survivor is read and closed; only a reader can tell a gap from an equivalent edit).
- Other languages and a score threshold stay out; a threshold needs the survivor data this spec produces.
- Today the check is started in the background before the reviewer and written after it; for the reviewer to judge equivalence before the tighten round, the survivors have to reach the reviewer (collect before the review, or a short follow-up the reviewer answers) without adding a pass when there is no survivor.
- The tighten round mirrors how a `SMOKE:` finding goes to the tester today; the new prompt wording needs a rules-register entry and stays within the recorded prompt size (spec 168), plus a changelog fragment and plugin version bumps.

## Open questions

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
