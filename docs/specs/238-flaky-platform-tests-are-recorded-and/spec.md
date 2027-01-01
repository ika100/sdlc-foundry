---
spec_id: 238-flaky-platform-tests-are-recorded-and
title: Flaky platform tests are recorded and quarantined and shards balanced by duration
status: done
priority: P2
shape: platform
tracks: [1265]
---

# 238 — Flaky platform tests are recorded and quarantined and shards balanced by duration

## Problem

The platform repo's own CI is often red, and every lane, fix round and the dispatcher waits on it through `cplat pr wait`. In the 14 days to 2026-12-06, 104 of 343 PR waits on the platform repo ended neither green nor merged (79 red, 10 errors, 7 timeouts, 5 failed merges, 3 other), and the p90 of successful waits was 76.9 min. Flaky tests (#1237, timing tests under load) kept main red and made the dispatcher escalate changes as code faults over unrelated tests, and shard 4/4 fails twice as often as shards 1 and 3. Nobody can tell today how many of the red waits were flaky tests rather than faults of the change, so the retro cannot rank the problem and a flaky test keeps blocking until someone fixes it by hand.

## Stories

As a maintainer reading the weekly retro, I want to see how many red tests passed on a rerun at the same commit, so that I can tell flaky tests from real faults and rank the work.

As an unattended run or a lane waiting on platform CI, I want a test that is known to be flaky to stop blocking my change while its issue is open, so that my change is not escalated for a test it did not touch.

As a maintainer, I want the 4 test shards to take about the same time, so that no shard is a fixed hotspot that is always the last and the most often red.

## Acceptance criteria

- **AC-238.1** Given a ci run of the platform repo in which between 1 and 5 tests of one shard fail (a timeout of spec 185 counts as a failure), when the shard's test run ends, then that shard reruns exactly those tests once at the same commit; a test that passes on the rerun is reported as `flaky` and does not fail the shard, a test that fails again is reported as `failed` and fails the shard; the shard's log ends with one line per rerun test, `<flaky|failed> <test id>`; with more than 5 failed tests, nothing is rerun and all of them fail the shard as today.
- **AC-238.2** Given a test reported as `flaky` (AC-238.1) in a ci run on main or on a pull request from a branch of the platform repo, when the ci run ends, then the `ci` workflow (with the report job of `template-install`, spec 276, which never runs for a pull request, the only workflow with permission to write issues) files it in the platform repo with the rules of spec 088 for deduplication, reopening and the daily cap (AC-088.7, AC-088.8, AC-088.14): a new issue titled `[auto] flaky test: <test id>` (at most 100 characters, the test id shortened from the left), with the line `Signature: flaky:<16 lowercase hex characters>` computed from the test id alone, the labels `triage`, `bug`, `auto-filed` and `flaky`, and a body naming the test id, the shard, the commit, the ci run link and the last 40 lines of its first failure; or one comment on the oldest open issue with that signature stating the occurrence number, the date, the commit and the run link.
- **AC-238.3** Given that filing fails (no permission to write issues, as on a pull request from a fork, no network, or the API refuses), when a `flaky` test is filed, then the result of the shard and of `ci-success` is the same as with filing, and the run's log says `not filed: <reason>` for that test.
- **AC-238.4** Given an open issue labelled `flaky` with a `Signature: flaky:` line, when a ci run starts, then the matching test runs in none of the 4 shards but in a separate `quarantined tests` job, whose result never fails `ci-success`, and whose log lists each quarantined test with its issue number and `passed` or `failed`; when that issue is closed, the next ci run runs the test in a shard again; when the open issues cannot be read, every test runs in a shard and the run's log says `quarantine list unavailable: all tests blocking`.
- **AC-238.5** Given a ci run that runs the cplat tests, when its coverage check runs, then every collected test ran in exactly one of the 4 shards or in the `quarantined tests` job, the union of these equals the full suite, and a run in which a test ran nowhere or twice fails. (replaces AC-112.10)
- **AC-238.6** Given the recorded per-test durations of the most recent green ci run on main, when a ci run splits the suite into 4 shards, then the split is the same for the same commit and the same recorded durations, a test without a recorded duration counts with the median recorded duration, every shard's log names its estimated total time, and the longest estimated shard is at most 1.1 times the mean estimated shard; when no recorded durations can be read, the run splits as today and its log says `no recorded durations: round-robin split`.
- **AC-238.7** Given the ci runs of the platform repo in the covered week and the week before, when the weekly retro (spec 090) is built, then it has a flaky-tests section with the number of rerun tests, the number reported `flaky` and `failed`, the flaky share of all rerun tests, the number of quarantined tests at the end of the week, and the 5 tests reported `flaky` most often with their counts and issue numbers, each figure with the previous week's value; a week without ci data says "no data for this week".
- **AC-238.8** Given the PR waits on the platform repo in the run store for the first 14 days after the release that carries this spec, when the report is read, then the share of waits that ended neither green nor merged is below 30.3 % (104 of 343 for the 14 days to 2026-12-06), the p90 of successful waits is below 76.9 min, and the retro of AC-238.7 shows a flaky share for each of the two weeks; the result is written into this spec.

## Non-goals

- Generated component, library and gitops repos: their CI is unchanged; this spec covers the platform repo's own `ci` workflow only.
- Fixing the flaky tests named in the problem (#1237, the timing tests of specs 185 and 178): they are filed and quarantined here and fixed in their own issues.
- Rerunning or quarantining in the template smoke jobs, the shape registry checks, the e2e workflows and the merge queue of spec 224.
- Changing `cplat pr wait`: its transient rerun of AC-079.2 stays as it is.
- Changing the number of shards (4) or the local test selection of spec 212.

## Assumptions

- **A1** The rerun happens inside the shard job, right after its test run, so a flaky test does not turn the run red and no whole-job rerun is needed (other option: `cplat pr wait` reruns the red shard job and records the outcome; affects AC-238.1).
- **A2** A test that fails and passes on its rerun counts as passed for that run and is filed instead of failing the change (other option: the run stays red and the test is only filed; affects AC-238.1, AC-238.3).
- **A3** At most 5 failed tests per shard are rerun; more failures point at a real fault and a rerun only adds time (other option: 10, or no limit; affects AC-238.1).
- **A4** Flaky issues reuse spec 088's signature line with the new kind `flaky`, its deduplication, its `Seen again after #<n>` reopening, its `wontfix` suppression and its cap of 10 new issues per 24 h, plus the label `flaky` (other option: a separate issue scheme; affects AC-238.2).
- **A5** A test is quarantined exactly while an open `flaky` issue carries its signature; closing the issue releases it, and an unreadable issue list makes every test blocking (other option: a committed quarantine list changed by pull request; affects AC-238.4).
- **A6** Durations come from the most recent green ci run on main, unknown tests count with the median, and the balance target is 1.1 times the mean estimated shard (other option: an average over the last 5 green runs on main; affects AC-238.6).
- **A7** The outcome target is "lower than the 14-day baseline" for both the red-or-failed share (30.3 %) and the p90 wait (76.9 min), as the issue's "Done when" states (other option: fixed targets such as 20 % and 45 min; affects AC-238.8).
- Decided by the user (2026-12-07, stop of spec-238.2): May the two key-order tests be updated: append "pr_wait_outcome" to the expected list in test_runs_report.py:143, and shift the slice to [-7:-5] in test_runs_report_unclassified.py:93, each with the comment 'AC-238.8 appends pr_wait_outcome'? Answer: "Approved and done by the user session: the two key-order tests append pr_wait_outcome (commit on the branch, test-diff approval recorded). Go on with t3."
- Decided by the user (2026-12-08, stop of spec-238.3): Update these four superseded tests to the spec 238 contract (needs [changes, shard-plan], if with !cancelled(), --shard-plan flag, cover needs incl. quarantined-tests, 127 line count counts only the sharded line)? Answer: "Approved by the user (2026-12-08): change the three older tests that pin the superseded ci.yml (test_fast_suite_112.py AC-112.10 lines, test_test_tools_127.py AC-127.5 lines) to the new layout the 238 contract requires, then continue the build."
- Decided by the user (2026-12-08, stop of spec-238.4): verification unit blocked: cplat quiet test-fast timed out twice at 9 min on an overloaded machine (load 77 then 115, no test failed); rerun the verification unit when the load drops Answer: "Load is down (15, was 77-115). Rerun the verification unit as it is; no code change."
- Decided by the user (2026-12-08, stop of spec-238.5): May the tightening of tests/cplat/test_fast_suite_112.py (one assertion data["root"] == "tests/cplat", comment names AC-238.1) stay as a changed test? Answer: "Yes: keep commit 61ea6a7b. Asserting that the shard report root is tests/cplat in test_fast_suite_112.py is an approved frozen-test change for spec 238 (the user approved spec 238's changes to older tests on 2026-12-08). It makes the test stricter, as AC-238.1 needs."
- Decided by the user (2026-12-08, stop of spec-238.6): Rebase feature/238 onto main and resolve scripts/cplat/autoissue.py (CAP = 10 and flaky kind changes), then land again? Answer: "Resolved: origin/main is merged into the branch (commit 4365f285, pushed). The autoissue kinds keep both token and flaky; this spec's ADR is renumbered 145 to 147, because main took 145. Go on and land PR #1328."
- Decided by the user (2026-12-08, stop of spec-238.7): Merge origin/main into feature/238 and resolve scripts/cplat/autoissue.py, then land again? Answer: "The conflict is already resolved: merge commit 4365f285 is on the branch, and GitHub reports PR #1328 MERGEABLE/CLEAN. The stop read GitHub's stale mergeable state right after that push. Land again."

## Notes for the architect

- Spec 112's design rejected a committed durations file because it goes stale and splits unknown tests badly; AC-238.6 reads the durations from recent ci runs instead and gives unknown tests the median.
- AC-212.7 keeps the dependency map and trace files out of CI; recording test durations in CI is a separate record and does not touch that map.
- The retro of spec 090 reads the private run store; the ci outcomes of AC-238.7 live in the public repo's ci runs, so the retro needs a way to read them for the covered week.

## Open questions

- ~~May the platform repo's `ci` workflow get permission to create and comment on issues in ika100/sdlc-foundry, so that it can file flaky tests from runs on main and on pull requests from branches of the repo (pull requests from forks keep a read-only token and file nothing, AC-238.3)? (suggested: yes, `issues: write` for the `ci` workflow only; affects AC-238.2, AC-238.3)~~ Answered 2026-12-06: yes, `issues: write` for the `ci` workflow only; forks file nothing (AC-238.2, AC-238.3).

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-06 created
- 2026-12-06 priority P2 given by you
- 2026-12-06 amended: issue permission answered (only the `ci` workflow gets `issues: write`, forks file nothing), folded into AC-238.2
- 2026-12-06 approved
- 2026-12-07 answer to the stop of spec-238.2 approved by the user: "Approved and done by the user session: the two key-order tests append pr_wait_outcome (commit on the branch, test-diff approval recorded). Go on with t3."
- 2026-12-08 answer to the stop of spec-238.3 approved by the user: "Approved by the user (2026-12-08): change the three older tests that pin the superseded ci.yml (test_fast_suite_112.py AC-112.10 lines, test_test_tools_127.py AC-127.5 lines) to the new layout the 238 contract requires, then continue the build."
- 2026-12-08 answer to the stop of spec-238.4 approved by the user: "Load is down (15, was 77-115). Rerun the verification unit as it is; no code change."
- 2026-12-08 answer to the stop of spec-238.5 approved by the user: "Yes: keep commit 61ea6a7b. Asserting that the shard report root is tests/cplat in test_fast_suite_112.py is an approved frozen-test change for spec 238 (the user approved spec 238's changes to older tests on 2026-12-08). It makes the test stricter, as AC-238.1 needs."
- 2026-12-08 building
- 2026-12-08 done
- 2026-12-08 answer to the stop of spec-238.6 approved by the user: "Resolved: origin/main is merged into the branch (commit 4365f285, pushed). The autoissue kinds keep both token and flaky; this spec's ADR is renumbered 145 to 147, because main took 145. Go on and land PR #1328."
- 2026-12-08 answer to the stop of spec-238.7 approved by the user: "The conflict is already resolved: merge commit 4365f285 is on the branch, and GitHub reports PR #1328 MERGEABLE/CLEAN. The stop read GitHub's stale mergeable state right after that push. Land again."
- 2026-12-30 amended: the report job of `template-install.yml` (AC-276.3) may write issues too; no other workflow may (AC-238.2), by the person's decision
