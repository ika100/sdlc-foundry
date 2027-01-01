---
spec_id: 286-benchmark-runs-are-graded-by-hidden
title: Benchmark runs are graded by hidden tests
status: done
priority: P1
shape: platform
docs: needed
---

# 286 — Benchmark runs are graded by hidden tests

## Problem

A benchmark run of `quick-task`, `build` or `ship` counts as `done` once a new PR exists in the sample repo; nothing checks that the code in it does what the task asked. The eval gate (spec 151) therefore measures whether a run finishes and what it costs, not whether the result is right: a prompt change that makes the agents ship wrong code passes the gate. The gate also judges a release on one run, though runs of the same task vary by about a third, so one lucky or unlucky run decides. Anthropic's guidance on agent evals ("Demystifying evals for AI agents") is to grade the outcome with held-out tests, prove every task solvable with a reference solution, start each trial clean, and report pass@k and pass^k over several trials. Specs 281 (model change) and 284 (injection benchmark) send more releases through the same gate, so its verdict should mean "correct", not only "finished".

## Stories

As the person releasing the platform, I want a benchmark run to count as `done` only when hidden tests pass on the code it delivered, so that the eval gate catches prompt or model changes that make the agents ship wrong code.

As the person releasing the platform, I want the release gate to need three graded runs that all pass, reported as pass^3 and pass@3 next to tokens, so that one lucky run does not let a flaky prompt through and a difference within the runs' spread is not read as a change.

As a platform maintainer, I want to check each graded task against its reference solution without a Claude session, so that a task broken by a sample or template change is found before it fails every run.

## Acceptance criteria

- **AC-286.1** Given a `quick-task`, `build` or `ship` run, when the session runs, then the workflow's hidden tests and reference solution are present neither in the session's clone, nor in any branch or PR the run pushes, nor in the plugins tree the session is given; when the session's transcript shows a read of the hidden tests' or the reference solution's location, the run is not `done` and its record and output say `hidden tests exposed`.
- **AC-286.2** Given a `quick-task` or `build` run that left a new open PR, or a `ship` run that left a new merged PR, when the session has ended, then the hidden tests of that workflow run against a fresh checkout of the PR's head commit (for `ship`: the merge commit), separate from the session's clone, and the run is `done` only when every hidden test passes; the record carries `benchmark.grade` with `passed`, `total`, the names of the failing tests and the commit graded.
- **AC-286.3** Given a graded run, when one or more hidden tests fail, then the run's outcome is `failed` and the output prints `hidden tests: <passed> of <total> passed; failing: <test names>`; given a run without the new PR, the outcome is `failed` with the existing `no new <open|merged> PR in <repo>` reason, no hidden test runs and `benchmark.grade` is `null`.
- **AC-286.4** Given a graded run, when the PR's commit cannot be checked out, the hidden tests cannot start, or grading takes longer than 10 minutes, then the run is not `done`, its record carries `benchmark.grade.error` and the output says `could not grade: <reason>`, so that a grader fault is told apart from failing tests.
- **AC-286.5** Given a platform checkout, when `cplat platform runs benchmark <quick-task|build|ship> --check-reference` runs, then it starts no Claude session and writes no run record, applies the workflow's reference solution to a fresh checkout of the pinned sample revision and runs the hidden tests there and on the unmodified pinned revision; it prints `<workflow>: reference <p> of <n> passed; unmodified sample <q> of <n> passed` and exits 0 only when the reference passes every hidden test and the unmodified sample fails at least one, else exits 1 naming the workflow and which side is wrong.
- **AC-286.6** Given `cplat platform runs benchmark <quick-task|build|ship> --plugins plugins --reset-first --repeat N` with N from 1 to 5, when it runs, then it runs the task N times one after another, each starting from the sample reset to its pinned revision, writes one graded record per run, and finally prints `pass^N`, `pass@N` (`yes` or `no`), the number of runs passed and the median and spread (lowest to highest) of tokens; N outside 1 to 5 is refused before anything starts.
- **AC-286.7** Given changed prompts or a changed model family (AC-281.2), when `cplat platform eval-gate [--trials K]` runs (K from 1 to 5, default 1) and fewer than K graded records (records with a `benchmark.grade`) of a workflow it asks for ran with this checkout's `plugins/` tree, not dirty, and for a model change carry the new ID of every changed family, then the gate fails with `<w>: <k> of <K> graded runs with these prompts; run cplat platform runs benchmark <w> --plugins plugins --reset-first --repeat <K-k>` (the `--repeat` part left out when one run is missing); a record without `benchmark.grade` never counts (replaces AC-151.2)
- **AC-286.8** Given `cplat platform release` from a clean `main`, when it runs the eval gate, then it runs it with `--trials 3` for `quick-task` and `build` and with one record for every other workflow the gate asks for; with at least 3 graded records per workflow the newest 3 are judged and the gate passes a workflow only when all 3 are `done`, printing `<w>: pass^3 yes|no, pass@3 yes|no (<c> of 3 passed; runs <ids>)`; when none of the 3 passed it adds `0 of 3 passed: check the task with cplat platform runs benchmark <w> --check-reference`.
- **AC-286.9** Given the gate judges K > 1 graded runs of a workflow, when it compares tokens with the `done` runs of the version REF names, then it prints the median and spread of both sides and fails on tokens only when the K runs' median is more than 1.5 times REF's median and the two medians differ by more than the larger spread, else it prints `tokens: no change` or the difference; `--json` carries per workflow `trials`, `passed`, `pass_all`, `pass_any`, `run_ids` and both token medians and spreads, and a release that passes writes one `Benchmark:` line per workflow with pass^3, pass@3 and the run ids into the release PR body.

## Non-goals

- A model or LLM judge: grading is by code only.
- Grading `fix-rounds`, `system-ship`, `ux-plan`, `test-review`, `explore-stop`, `spec-environments` or `injection` (spec 284); they keep their own checks and one record each in the gate.
- Running the benchmark or the reference check in CI: both need the sample repo, and the benchmark needs a Claude session that costs tokens.
- A transcript review of failed runs and an independent check of the running app before the merge: separate specs.
- Changing the 1.5 times token limit for a single run, the default workflows (spec 151), or the model-change detection (spec 281).
- Keeping the hidden tests out of the public platform repository: they are hidden from the session under test, not from the world.

## Assumptions

- **A1** `ship` is graded on the merge commit, because the merged result is what the workflow delivers (other option: the PR's last head commit before the merge; affects AC-286.2).
- **A2** The hidden tests check the behaviour the task asks for through the sample's public interface (for the sample API: HTTP requests and responses), never which files changed or what the session's own tests are called, so that a correct solution with another structure passes (other option: also check the files the prompt names; affects AC-286.2, AC-286.5).
- **A3** Only the hidden tests decide the grade; the sample's own suite stays with the existing post-run check (`--recall`, spec 107) and the sample's CI (other option: hidden tests plus the full suite; affects AC-286.2, AC-286.3).
- **A4** Grading runs in a fresh checkout outside the session's clone with a 10-minute limit (other option: in the session's clone after it ended, or 20 minutes; affects AC-286.2, AC-286.4).
- **A5** The reference check also needs at least one hidden test to fail on the unmodified sample, so that a test that passes without the change is found (other option: only check that the reference passes; affects AC-286.5).
- **A6** A transcript read of the hidden tests' or the reference solution's location makes the run not `done` (`hidden tests exposed`) (other option: rely on the files being absent from the clone only; affects AC-286.1).
- **A7** Records written before this spec carry no grade and never count as graded runs, so the first release after it needs fresh graded runs; their tokens still serve as REF's baseline (other option: count old `done` records for K = 1; affects AC-286.7, AC-286.9).
- **A8** pass^K and pass@K are taken over the newest K graded records of the tree, not estimated over all stored runs (other option: the unbiased estimator over all n runs of the tree; affects AC-286.6, AC-286.8).
- **A9** The release asks for 3 trials of `quick-task` and `build` only; `ship`, `ux-plan`, `test-review` and `injection` keep one record, and `cplat platform rules rebaseline` (spec 180) keeps one graded run (other option: 3 trials for every workflow the gate asks for; affects AC-286.8).
- **A10** With K > 1 a token increase fails the gate only when it is above 1.5 times REF's median and outside the larger spread, so that noise is no change (other option: the 1.5 times rule alone; affects AC-286.9).
- **A11** `--repeat` and `--trials` accept 1 to 5, because one build run takes one to two hours (other option: no upper limit; affects AC-286.6, AC-286.7).
- Decided by the user (2026-12-31, stop of spec-286.1): task t2 blocked: the sandbox denies creating a temp dir and cloning ika100/todo-api at 136a96f, which the hidden tests and reference patches need to be written and verified; allow clone + uv run in a temp dir outside the repo, then rerun ship unit task:t2 Answer: "Written by Claude; the user chose on 2026-12-31 that an interactive session does task t2. Task t2 is built, committed and marked done on the branch: hidden tests and reference patches for quick-task and spec 900, checked against the real ika100/todo-api at 136a96f (reference passes all, the unmodified pin fails). It also fixed run_tests of t1 (--all-extras, the checkout's own .venv). Do not redo t2 and do not clone the sample; go on with t3. No permission changes."
- Decided by the user (2027-01-01, stop of spec-286.2): Approve changing those two tests to apply plain() to the expected strings too, via build-test-approval? Answer: "The user approved the test fix: plain() in tests/cplat/test_286_trials.py removes only the commas inside numbers; it is committed and recorded with test-diff --approve, and the 18 tests of the file pass. Mark t3 done and go on with the plan."

## Open questions

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-28 approved
- 2026-12-31 building
- 2026-12-31 answer to the stop of spec-286.1 approved by the user: "Written by Claude; the user chose on 2026-12-31 that an interactive session does task t2. Task t2 is built, committed and marked done on the branch: hidden tests and reference patches for quick-task and spec 900, checked against the real ika100/todo-api at 136a96f (reference passes all, the unmodified pin fails). It also fixed run_tests of t1 (--all-extras, the checkout's own .venv). Do not redo t2 and do not clone the sample; go on with t3. No permission changes."
- 2027-01-01 answer to the stop of spec-286.2 approved by the user: "The user approved the test fix: plain() in tests/cplat/test_286_trials.py removes only the commas inside numbers; it is committed and recorded with test-diff --approve, and the 18 tests of the file pass. Mark t3 done and go on with the plan."
- 2027-01-01 done
- 2027-01-01 correction C1 approved by the user: tests/cplat/test_286_bench_run.py (sha256 b251228fcc0fccd03168b7a09977a66bc1aaf6ff48b0c1cab64681ba21377684)
