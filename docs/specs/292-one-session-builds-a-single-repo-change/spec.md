---
spec_id: 292-one-session-builds-a-single-repo-change
title: One session builds a single-repo change, as an option
status: done
priority: P1
shape: platform
docs: needed
---

# 292 — One session builds a single-repo change, as an option

## Problem

Planning and building split one change among an architect, a tester, coders, a reviewer, a docs writer and the sessions that coordinate them. On one hard task (PR #1849) this took 57 to 60 minutes and about USD 10.80 per run. One session with only the repo's `CLAUDE.md`, hooks and checks took 11 to 12 minutes and about USD 2.60. Both passed all 80 hidden tests in 2 of 2 runs, and their own tests caught nearly the same share of observable planted faults (223 of 228 and 222 of 229). In the full run that was broken down, coordination was about half of the cost. Acceptance tests that are locked before the code caused about 100 of 367 stops in 45 days.

The evidence is thin: one Python service, two runs per setup on that task, and no review step in the one-session runs. So this spec adds the one-session build as an option to try and measure, and leaves the default alone.

## Stories

As a developer with an approved spec for one repo, I want one session to write code, tests and docs together, so that a change costs less time and money and does not stop on a test that was locked too early.

As the person who merges, I want automatic checks and a reviewer who did not write the code to judge the result and every changed test, so that a build without locked tests cannot get green by weakening them.

As the platform maintainer, I want each run to record which path built it, so that I can compare both before I decide on the default.

## Acceptance criteria

"Today's path" is plan and build with role agents and locked acceptance tests. "The option" is `--one-session`. "The checks" are lint, types, tests with the coverage limit, the security scan, the image build of a deployable shape, the criterion trace and the fault check (`cplat spec mutate`).

- **AC-292.1** Given an approved spec, when `/component:build <id> --one-session` or `/component:ship <id> --one-session` runs, then one building session reads the spec and the code and writes code, tests and docs, without a `plan.md`, without a commit of locked tests, and without an architect, tester, coder, quality, security, deployment or docs-writer agent; the only other agent before the PR is the reviewer of AC-292.6.
- **AC-292.2** Given a build or ship started without the option, when it runs, then it takes today's path with the same steps, agents and locked tests as before; the dispatcher, `/system:ship` and the next step that `cplat next` suggests never add the option by themselves. (guard)
- **AC-292.3** Given the option, when the repo's shape is not `service-python`, `library-python` or `platform`, the spec has a `parent:` (it is a part of a system spec), it has more than 12 active criteria, or today's path has already started on it (a `plan.md` or a commit of its acceptance tests exists), then the command starts no session, changes no file, branch or status, and prints `one-session build refused: <reason>` and the command for today's path.
- **AC-292.4** Given the building session says it is finished, when its work is committed, then `cplat`, not the session, runs the checks on that commit and records each result; the review starts only when lint, types, tests, security scan, image build and criterion trace are green.
- ~~**AC-292.5**~~ superseded by AC-294.1 on 2026-12-30: Given the option, when the fault check runs, then it tries every fault it selected (at most 20, of today's kinds) within 30 minutes instead of 90 seconds and reports faults tried, faults caught and each survivor. When it could not try them all, `verification.md`, the summary at the top of the PR and the final report say `fault check incomplete: <n> of <m> faults tried`, so that the person sees it before merging. When no source line changed that it can check, the same places say `fault check skipped: no changed source line`. Neither line nor the score alone stops the build.
- **AC-292.6** Given green checks, when the review runs, then a newly started agent that cannot change files gets the spec, the diff against `main`, the check results with every surviving fault, and the list of AC-292.7, but nothing the building session said or summarized. It writes one verdict per active criterion (`met` or `not met`, with the test that proves it) and one per survivor (`gap`, or `not observable` with a reason). A `not met`, a `gap` or a missing verdict is a refusal.
- **AC-292.7** Given a diff that changes, removes or skips a test that exists on `main`, or loosens a check (a lower coverage limit, an excluded test or path, a disabled or suppressed rule), when the review starts, then `cplat` lists each of them from the diff, and the reviewer judges each as `allowed`, naming the criterion that needs it or why the test still checks as much as before, or as `refused: <reason>`. A listed item without a judgement counts as refused. The list with its judgements is in `verification.md` and in the PR.
- **AC-292.8** Given a red check or a refusal, when the build goes on, then the findings go back to the building session, and afterwards all checks and a review by another new agent run again. After 3 such rounds in one build, whatever their causes, the next red check or refusal stops it: no PR is opened (one that is already open stays open and is reported as not ready), the commits stay on the feature branch, and the stop names each open finding.
- **AC-292.9** Given a spec that is too large for one session, when the building session ends or reaches the run's budget while an active criterion has no test or the session reports it as not done, then the build stops with `not finished in one session: <n> of <m> criteria done, missing: <ids>` and the advice to split the spec or use today's path; no review runs, no PR is opened, and the spec does not become `done`.
- **AC-292.10** Given an interrupted one-session build or ship, when the same command runs again, with or without the option, then it prints `continues: one-session build`, goes on from the last commit on the same path, keeps the number of rounds used, and does not repeat a check or review that already passed for that commit.
- **AC-292.11** Given a passed review, when a ship with the option goes on, then it opens the PR, waits for CI and ends at the open PR once CI is green, saying that a person merges it. It never merges by itself, also when it is continued later, and refuses `--merge`. When code, a test or a check setting changes after the review (for example to fix a red CI), the checks and a new review must pass again before the PR is reported as ready, and count as a round of AC-292.8. A conflict with `main` stops for the person instead of starting a re-plan. After the person merged, everything works as after today's `/component:ship <id> --no-merge`: the spec's status `done` reaches `main` with the PR, and `/component:ship <id>` run again waits until dev runs the merged build.
- **AC-292.12** Given any build or ship, when its run record is written, then it holds `build_path: one-session` or `build_path: role-agents`, and `cplat platform runs report` shows runs, cost, minutes, fix rounds and stops separately for each. The PR of a one-session build names the path and the rounds used and does not claim that the tests were written before the code. A one-session run never counts as `full` in a comparison of spec 291 or as a run or baseline of the release gate.

## Non-goals

- Changing the default. That is a later decision with its own spec, after a comparison of three tasks with three runs each in which the option passes every hidden test, catches at least as many planted faults as today's path and costs at most half.
- Merging unattended on this path. A person merges every PR of a one-session build until that comparison is done; lifting this is part of the same later decision and its spec.
- Running that comparison, or adding the option as a fourth setup to spec 291.
- Removing role agents or locked tests from today's path, or changing its 90-second fault check.
- Changes across several repos: system specs and their parts keep today's path.
- Freezing or removing a language template, or a fault check for more languages.
- Using the option for `/component:fix`.
- Skipping the spec: the option still needs an approved one.

## Assumptions

- **A1** The option is a flag for each run, `--one-session`, on build and ship (other option: a setting per repo or a field in the spec, which is easier to forget; affects AC-292.1, AC-292.2).
- **A2** Decided by the maintainer 2026-12-29: a ship with the option always stops at the open PR with green CI, and a person merges, until the comparison with today's path is done (other option: merge and deploy without a person when all checks and the review pass, as today's path does; affects AC-292.11).
- **A3** Acceptance tests are not locked before the code on this path; the fault check and the review of changed tests take the place of the lock (other option: lock them, which brings the stops back; affects AC-292.1, AC-292.7).
- **A4** Shapes without a fault check are refused, because it is half of the safety net (other option: allow them with the review alone; affects AC-292.3).
- **A5** More than 12 active criteria are refused at the start, the number above which `cplat spec check` warns today (other option: only stop when the session does not finish; affects AC-292.3, AC-292.9).
- **A6** The fault check gets 30 minutes, because the full test command runs once per fault. It uses no tokens (other option: no time limit; affects AC-292.5).
- **A7** An incomplete fault check still opens the PR and is stated at its top. It needs no hold of its own, because a person merges every PR of this path (other option: stop before the PR; affects AC-292.5).
- **A8** No minimum score: the reviewer judges each survivor, because some faults cannot be observed (other option: stop below 90 % caught; affects AC-292.5, AC-292.6).
- **A9** Red checks and refusals share one limit of 3 rounds (other option: 2 rounds for each cause, as in today's path; affects AC-292.8).
- **A10** The run keeps today's default budget for a run without a plan, USD 15 and 180 minutes, unless the repo or the command sets another (other option: a lower one for this path; affects AC-292.9).
- **A11** The path is fixed when a build starts. To change it, the person starts over on a clean branch (other option: switch midway, but today's path expects tests that were red before the code; affects AC-292.3, AC-292.10).
- **A12** A merge conflict stops for the person, because there is no plan to re-plan (other option: give it to the building session as a round; affects AC-292.11).

## Notes for the architect

- An ADR is needed: this path departs from reviewed and locked acceptance tests before the code (ADR-026 decision 5, ADR-101, 121, 131, 149, 152, 154). They stay in force for today's path, as does AC-267.3.
- The stop at the open PR can reuse `--no-merge`, which unit sessions of an unattended run already keep. Today `--merge` can switch it off on a started run, so this path has to refuse that. ADR-028 rests the unattended merge on tests written before the code, which this path does not have.
- Code that expects a plan or a red-tests commit today: the units of an unattended run and their checkpoints, the ship phases (`plan` comes first), the task count in the ship report, the budget by plan size, `cplat next` for a `building` spec without a plan, and the land re-plan.
- Without a red-tests commit, `cplat spec test-diff` falls back to every changed test file that names a criterion of the spec being built. On this path that would report new tests as changed ones, also in the ship's `pr` and `land` phases.
- `cplat spec set-status done` needs only a passing `verification.md`, so the reviewer's report can keep today's format.
- `cplat spec mutate` already has `--budget`. One fault's test run is cut off at 120 seconds, so 20 faults can take longer than 30 minutes in a slow suite.
- The PR template's checklist says that acceptance tests were written before the code; that line is wrong for this path.
- The steps between the building session and the reviewer should be code, not a coordinating session, because coordination is the cost this option removes.
- A red security scan can still use `cplat deps patch` first. On one measured task only the full setup updated a dependency with known holes.
- `cplat spec mutate` covers only Python source. A platform change to prompts or templates alone gets the skipped line of AC-292.5 and rests on the review.

## Open questions

## Changelog

- 2026-12-29 created
- 2026-12-29 priority P1 proposed: P1: normal bug or feature
- 2026-12-29 a one-session ship always stops at the open PR and a person merges (decided by the maintainer): AC-292.5, .8 and .11, A2 and A7 changed, one non-goal and one note for the architect added
- 2026-12-29 approved
- 2026-12-29 building
- 2026-12-30 done
- 2026-12-30 AC-292.5 superseded by AC-294.1 (spec 294: the one-session fault check has no maximum number of faults)
