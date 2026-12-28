---
spec_id: 268-a-targeted-test-run-seeds-the-wheel
title: A targeted test run seeds the wheel cache only when needed
status: done
priority: P1
shape: platform
---

# 268 — A targeted test run seeds the wheel cache only when needed

## Problem

Every run of the cplat tests hard-links the whole persistent test wheel cache (spec 208, A10) into the run's own uv cache before the first test starts, whether or not any test of the run starts a nested uv. That cache has grown to about 66,000 files (1.4 GB), so seeding alone now costs about 20 s per run: on 2026-12-21 a targeted run of one test file took 21 s of wall clock for 1.1 s of tests, and the profile put 21.8 of 22.2 s in seeding. A build pays this for every targeted test run: red checks, each coder's tests and fix rounds. The mutation check (specs 152, 267) runs the tests once per mutant, so only 3 of its 20 mutants fit into its 90 s budget. A run whose tests never start uv should not pay for a cache it never uses.

## Stories

- As a coder agent or platform developer running one test file, I want the run to take about as long as its tests, so that red checks and fix rounds are not slowed by setup the tests do not use.
- As the build's mutation check, I want each mutant's test run to cost only its tests, so that all mutants up to the limit fit into the existing budget.
- As the author of a test that starts a nested uv, I want it to find the same warm wheel cache as today however the suite is started, so that it never downloads its dependencies again.

## Acceptance criteria

- **AC-268.1** Given a warm test wheel cache and a run of the cplat tests in which no test starts a nested `uv` process or otherwise uses the run's uv cache, when the run ends, then it created no hard link to and no copy of any file of the test wheel cache, and the test wheel cache has the same entries as before.
- **AC-268.2** Given a warm test wheel cache that holds every dependency of an inline script, when a test starts a nested `uv run` of that script with uv set to offline mode, then the script runs successfully, in each of these runs: the test alone, a targeted run of its file, a run that also contains tests that start no uv and run before it, and the full suite, each both serial and with `-n auto` xdist workers; and when two tests on different xdist workers start such a run at the same time, both succeed.
- **AC-268.3** Given a run in which a test's nested uv downloaded a wheel that the test wheel cache lacked, when the run ends and its background removal has completed, then the test wheel cache holds that wheel; and given a missing or unreadable test wheel cache, when a test starts a nested uv, then the run passes and is only slower. (guard)
- **AC-268.4** Given the developer's uv cache before a run of the cplat tests through any entry point of AC-208.1, when the run ends, passing or failing, then that cache has the same entries as before, a passing run leaves nothing under the user's pytest temp root (AC-208.3), and a failing run keeps exactly what AC-208.4 and AC-208.5 keep, in runs with and without a test that starts a nested uv. (guard)
- **AC-268.5** Given the developer's machine with a warm test wheel cache of at least 60,000 files and a warm test launcher environment, when `devbox run test-fast -- tests/cplat/test_267_mutation_platform.py` runs 3 times in a row, then the median wall clock is at most 5 s; the three times and the cache's file count are recorded in the pull request.
- **AC-268.6** Given the same machine and cache as AC-268.5 and spec 267's platform branch, when `cplat spec mutate 267-a-build-acts-on-mutation-survivors` runs with its default limit of 20 mutants and its default 90 s budget, then its report counts every mutant up to the limit as tested (killed or survived) and none as left untested for time; the report line is recorded in the pull request.
- **AC-268.7** Given a full local `devbox run test-fast` on the same machine before and after this change, when the wall times are compared, then the run after the change takes at most 5% longer, and the CI test shards' summed duration on the change's pull request is at most 5% longer than on the latest green run of main; all numbers are recorded in the pull request.

## Non-goals

- Shrinking, pruning or re-bounding the test wheel cache (its 2 GB bound of spec 208 stays as it is).
- Making the tests that do start a nested uv faster, or the full suite faster than today.
- The e2e scripts' throwaway uv caches (spec 208, AC-208.2), which are not seeded.
- The test setups of generated repos.
- Changing the mutation check's limit, budget or selection of mutants.

## Assumptions

- **A1** The timing criteria AC-268.5, AC-268.6 and AC-268.7 are measured checks outside the unit suite, run by hand on the developer's machine and recorded in the pull request (and the verification notes), because wall-clock bounds on a shared or loaded machine make unit tests flaky; the unit suite proves the cause deterministically through AC-268.1 (no seeding without uv) and AC-268.2 (a uv-using test still works offline) (other option: an in-suite timing test with a generous margin; affects AC-268.5, AC-268.6, AC-268.7).
- **A2** "Uses the run's uv cache" is detected by the platform itself: a test author adds no marker or declaration, so a new test that starts uv gets the warm cache without knowing about this spec (other option: tests declare their need with a marker, and a check fails an undeclared test that starts uv; affects AC-268.1, AC-268.2).
- **A3** Seeding happens at most once per run (per xdist worker set, never once per test), so a run of many uv-using tests pays it once, as today (other option: seed only the entries each test needs; affects AC-268.2, AC-268.7).
- **A4** AC-268.2 proves the warm cache by running the nested uv in offline mode, so a test fails instead of silently downloading (other option: count network requests; affects AC-268.2).
- **A5** "Does not get worse" for the full suite and CI is read as at most 5% longer wall time, the measurement noise seen between local full runs (other option: 0%, or spec 208's 10%; affects AC-268.7).
- **A6** The 5 s bound of AC-268.5 is checked with a cache of at least 60,000 files, close to today's 66,013, so that a shrinking cache cannot make the check pass by itself (other option: any warm cache; affects AC-268.5, AC-268.6).
- **A7** Spec 208's isolation, cleanup and retention stay as they are (affects AC-268.4) (decided in explore).
- **A8** A test that starts a nested uv sees the same warm cache as today in every entry point, serial and with xdist (affects AC-268.2) (decided in explore).
- **A9** CI behaviour and the full-suite run time do not get worse (affects AC-268.7) (decided in explore).

## Notes for the architect

- Found while checking why spec 267's first mutation check ran only 3 of 20 mutants; the profile put 21.8 of 22.2 s in seeding, 17.7 s of it in creating hard links.
- About 15 test files start nested uv (for example the cluster fixtures, the pins test, the detached-python and stable-python tests).
- Spec 208's design is expected to change (when seeding happens). No criterion of spec 208 states when seeding happens (its A10 says only that the run cache is seeded), so no 208 criterion is superseded; AC-268.4 keeps 208's criteria as guards.

## Open questions

none

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 approved
- 2026-12-21 building
- 2026-12-22 done
