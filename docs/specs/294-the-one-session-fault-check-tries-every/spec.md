---
spec_id: 294-the-one-session-fault-check-tries-every
title: The one-session fault check tries every fault it can
status: done
priority: P1
shape: platform
docs: needed
---

# 294 — The one-session fault check tries every fault it can

## Problem

A one-session build has no locked acceptance tests. Its safety net is the fault check and the review (spec 292). The fault check stops at 20 faults, even when the change offers many more. A test gap that these 20 do not hit is never shown to the building session or the reviewer.

In the comparison of 2026-12-30, the harder task "safe edits" offered about 150 possible faults. The tests of the three one-session runs caught 314 of 334 noticeable planted faults (94 %), those of today's path 333 of 341 (98 %). This is the one limit of that comparison that the option missed, so it is the next thing to fix before anyone can discuss a wider use.

## Stories

As a developer who builds with `--one-session`, I want the fault check to try as many faults as its time allows, so that missing tests are found before the PR and not after a later mistake.

As the person who merges, I want to see how many of the possible faults were tried, so that I know how far I can trust the tests.

As the platform maintainer, I want the comparison on the harder task repeated, so that I know whether the change closed the gap.

## Acceptance criteria

"The option" is `--one-session`. "Possible faults" are all faults of today's kinds in the changed source lines, without a maximum. "The time limit" is 30 minutes for the fault check of one round. "Survivor" is a fault that the tests did not catch.

- **AC-294.1** Given the option, when the fault check runs, then no maximum number of faults applies: it goes on until every possible fault is tried or the time limit is reached. `verification.md`, the summary at the top of the PR and the final report say `fault check: <n> of <m> faults tried, <c> caught`, or `fault check incomplete: <n> of <m> faults tried, <c> caught` when `n` is below `m`; `m` always counts all possible faults. An incomplete check has tried at least one fault in every changed file that has any, if `n` is at least the number of these files. When the tests are red before the first fault, `n` is 0; when no source line changed that it can check, the same places say `fault check skipped: no changed source line`. None of these lines, and no score, stops the build by itself. (replaces AC-292.5)
- **AC-294.2** Given the option, when the check spends less time on a fault than a run of the whole fast test suite takes, then its results stay as strict as before: a fault is a survivor only after the whole fast suite passed with it, and caught only when a test failed or hung with it. A fault whose test run was cut off by the time limit counts as not tried.
- **AC-294.3** Given a second or third round, when its fault check runs, then it tries the survivors of the earlier round first. It takes over an earlier `caught` without a new try only when neither the fault's source file, nor the test file that caught it, nor a shared test setup file has changed since; every other possible fault is tried again. Taken-over faults count as tried and caught, and the line of AC-294.1 then ends with `(<k> from an earlier round)`. An earlier survivor that still exists but was not reached in time stays on the list of survivors, marked `not tried again`.
- **AC-294.4** Given survivors, when the review starts, then the reviewer gets every one of them, however many there are, sorted by file and line. Survivors of the same line stand together under that line's source text, and each has its own id and says what was changed. The reviewer is told that `not observable` holds only when no input, output, stored data or error could show the fault, and that a doubtful one is a `gap`. Each survivor still needs its own verdict (AC-292.6), and `verification.md` lists all of them in the same order with verdict and reason.
- **AC-294.5** Given a build on today's path, or `cplat spec mutate` without the option, when the fault check runs, then its maximum of 20 faults, its 90 seconds, its choice of tests, its report and what follows from it (spec 152, AC-267.3) are as before. (guard)
- **AC-294.6** Given the built change, when the three one-session runs of "safe edits" from 2026-12-30 are repeated once with the same task, hidden tests, number of planted faults (120 per run) and rule for noticeable faults, then: every run passes all 80 hidden tests; the tests of the three runs together catch at least 97 % of the noticeable faults; the median cost is at most USD 5.37; and the first fault check of each run tries at least 80 % of its possible faults within the time limit. The comparison page shows each value next to that of 2026-12-30, also when a limit is missed, together with the missed faults that a caller can notice, how many of those the reviewer had called `not observable`, the minutes, the rounds and the models. This run is a done-condition, made by a person or a session after the build, not a CI job.

## Non-goals

- Changing the default. `--one-session` stays an option that a person chooses for each run (AC-292.2).
- The larger comparison of three tasks with three runs each.
- Any change to today's path or to its fault check.
- More rounds: the limit of 3 stays (AC-292.8).
- A minimum score that stops a build, or an extra session that only strengthens tests.
- New kinds of faults, or a fault check for more languages.

## Assumptions

- **A1** The time limit holds and "try them all" gives way. Nobody can promise all faults for every repo: with the whole suite for each fault, 30 minutes hold about 40 to 60 of the 150. What was not tried is stated, never hidden (other option: a longer limit or none, which can add hours over three rounds; affects AC-294.1).
- **A2** Every round has its own 30 minutes, as today, so three rounds can still take 90 minutes. Taking over results makes later rounds shorter in most cases (other option: 30 minutes for all rounds together, which could leave the last round unchecked; affects AC-294.1, AC-294.3).
- **A3** A caught fault is not tried again while its source file and the test that caught it are unchanged. A change elsewhere could in rare cases still matter; the checks and the review look at the whole change again (other option: try everything again in each round; affects AC-294.3).
- **A4** The reviewer judges each survivor singly, without a maximum for the list, because a cut list would hide gaps again (other option: one verdict for a group; affects AC-294.4).
- **A5** A doubtful survivor is a `gap`. In all six runs of 2026-12-30 the reviewer called every survivor `not observable`, and with more survivors a wrong verdict costs more. The price can be an extra round (other option: leave the instruction as it is; affects AC-294.4).
- **A6** "The level of today's path" means at least 97 %, all three runs together. Today's 98 % is 8 misses in 341; 97 % allows about 10, which is within chance. The earlier 94 % was 20 misses (other option: exactly 98 % or more, which chance alone could fail; affects AC-294.6).
- **A7** The 80 % of faults tried is a floor for a task of this size, not a promise for other repos. By a rough estimate all 150 just fit into 30 minutes if a caught fault takes seconds, but survivors always need the whole suite (other option: 100 %; affects AC-294.6).
- **A8** Today's path is not run again; its values of 2026-12-30 are the measure, and USD 5.37 is half of its median of USD 10.74 (other option: three new full runs for about USD 32; affects AC-294.6).
- **A9** The three runs cost about USD 12 to 15 in total. All three count. Only a run that broke because of its setup is replaced, and a second attempt needs the maintainer's OK (other option: repeat until the limits are met, which proves nothing; affects AC-294.6).

## Notes for the architect

- Lifting the maximum alone is not enough. One way to save time: run the tests that reach the changed line first, stop at the first failure, and run the whole suite only for faults that are still alive. How to do it is open.
- Faults run one after another today because suites with a shared Postgres would see each other's data. Any parallel run has to solve that first.
- Taking over a result needs the test that caught the fault on record. A fault that was caught by a hanging test has none, so it is tried again.
- Line numbers move when a round edits the source file, so finding an earlier survivor again needs more than its line number (AC-294.3).
- One fault's test run is cut off at 120 seconds and then counts as caught. A suite that needs longer than that by itself would make every fault look caught.
- The maximum and the time limit of the option are set in two places today.
- ADR-181 names "at most 20 faults in 1,800 s"; that sentence, the page on unattended delivery and the comparison page need the new text. Tests that cite AC-292.5 move to AC-294.1.
- AC-294.6 has no automated test, like AC-262.7. The planted faults of the proof may be of the same kinds as those the check tries, so the missed faults that a caller can notice (8 against 3 last time) are the more independent sign.

## Open questions

## Changelog

- 2026-12-30 created
- 2026-12-30 priority P1 proposed: P1: normal bug or feature
- 2026-12-30 approved
- 2026-12-30 building
- 2026-12-30 done
- 2026-12-31 correction C1 approved by the user: tests/cplat/test_294_fault.py (sha256 9f46d24c5251084808a3f4c839c85d122b557f80defd03f49a367f3e2424f6ca)
