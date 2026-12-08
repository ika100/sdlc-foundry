---
spec_id: 230-pre-freeze-acceptance-test-check-test
title: Pre-freeze acceptance-test check; test-diff approves added tests
status: building
priority: P1
shape: platform
tracks: [1046]
---

# 230 — Pre-freeze acceptance-test check; test-diff approves added tests

## Problem

In week 47, 42 unattended runs stopped for a decision (63 the week before). Most were a build unit that had finished its code and was then blocked by a frozen acceptance test. That test contradicted the design, the spec or another acceptance test: a fixture bug, or pairs of tests that ask for incompatible outcomes, seen across about a dozen specs. The review before the freeze (AC-179.5) compares each test only with its own criterion and with the design's contract section. It does not compare it with the design's decisions and data rules, or with the other tests, so these contradictions freeze and surface only after a coder has spent its round. On the comparison side, `cplat spec test-diff` refuses an edit that only adds new tests to a frozen file and leaves every existing test and assertion untouched, so a person has to approve a change that weakens nothing. On the platform repo, `svc:coder` refused test diffs per run rose to 0.81 (0.19 the week before).

## Stories

As someone shipping unattended, I want the review before the freeze to check each acceptance test against the whole design and against the other acceptance tests, so that a test the build can never satisfy goes back to the tester before any coder runs.

As someone shipping unattended, I want `cplat spec test-diff` to accept an edit that only adds tests to a frozen file, so that an added test that weakens nothing never stops a run.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat` and the build command).

## Acceptance criteria

Acceptance tests checked against the design and against each other before they freeze.

- **AC-230.1** Given a build whose red-tests step has written the acceptance tests, when that step ends and before the tests freeze (AC-169.1), then a review checks each acceptance test against its criterion, against every section of `design.md` (decisions, contract, data and any other section, not only the contract) and against the other acceptance tests in the trace. It reports each contradiction as one finding giving the test, the criterion id, a kind and what contradicts. The kinds are: `fixture` (fixture data contradicts the test's own assertion); `contract` (an asserted message, field, status or exit code that the contract does not define, or defines differently); `design` (the test requires behaviour that a design decision or data rule excludes, for example the design writes errors to stderr while the test reads them from stdout); `test pair` (two tests that expect different outcomes for the same input and starting state; the finding names both tests); `criterion` (an expected text that the specified behaviour cannot produce). With no finding, the tests freeze at once with no further tester round. (replaces AC-179.5)
- **AC-230.2** Given a fixture spec with a design and a trace holding exactly one seeded contradiction of each kind in AC-230.1, plus two tests that agree with the criteria, the design and each other, when the test review of AC-230.1 runs on it, then it reports each seeded contradiction with its kind (for `test pair`, naming both tests) and reports no finding on the two consistent tests.
- **AC-230.3** Given the review's findings, when `cplat component build reviewed <id> --finding '<kind>'...` runs with one `--finding` per finding, then the reviewed commit's body records `findings: <n> (<kind> <count>, …)`, listing only the kinds found. A kind outside the five of AC-230.1 makes the command exit 1, naming the allowed kinds, with no commit made. `--findings <n>` without kinds is still accepted and records `findings: <n>` as before.

Added tests in a frozen file.

- **AC-230.4** Given a frozen Python acceptance test file whose only differences from the frozen commit are added test functions (at module level or inside an existing test class) with names new to the file, together with the changes AC-205.2 accepts, where every test and every other statement of the frozen version is unchanged and each added test names at least one active criterion of a judged spec, when `cplat spec test-diff <red>` runs, then the file passes with the line `added tests only: <test names>` (followed by `; no assertion changed: <kinds>` when AC-205.2 changes are present too). The command exits 0, and nothing is recorded with `--tighten` or `--approve`. Added helper functions, helper classes and fixtures that are not autouse are accepted along with the added tests, as long as their names are new to the file and the frozen version does not already refer to those names.
- **AC-230.5** Given a frozen test file whose change AC-230.4 would otherwise accept, when the change also does any of the following, then `cplat spec test-diff <red>` refuses the file with the same first reason as before this spec: it adds a definition whose name already exists in the file or is already referred to by the frozen version; it adds a module-level or class-level statement that is not an import or a function or class definition (for example `pytestmark = …` or a changed constant); it adds an autouse fixture; it adds a skip or xfail marker or call; it adds a test that names no criterion, or only criteria that are not active in a judged spec; it changes or removes any part of a frozen test. The type-only, helper and tightening paths (AC-179.4, AC-171.7, AC-165.1) apply unchanged.
- **AC-230.6** Given the fallback selection of AC-172.2 and a Python test file that did not exist at the base, defines at least one test and names an active criterion of a judged spec, when `cplat spec test-diff <base>` runs, then the file passes with `added test file: <test names>` instead of being refused as `new or deleted file`. A deleted frozen file, or a new file that defines no test or contains an autouse fixture, is refused as before.

## Non-goals

- Blocking the freeze, or escalating, on a test-review finding the tester left unresolved: AC-179.6 stays. The tester gets the findings once, and unresolved ones are listed for the person.
- A second review round, or a review that changes tests itself (spec 179 Non-goals).
- Letting a coder change a frozen acceptance test, or accepting any change to an existing test, fixture or assertion without a record: those keep the paths of specs 165, 171, 179 and 205.
- Accepting added tests without a record in TypeScript/JavaScript, Go, Java or .NET acceptance tests: those keep today's refusal and the recorded `--tighten` path (AC-169.3).
- A mechanical (non-agent) detector of contradictions between tests or between a test and the design.

## Assumptions

- **A1** The pre-freeze check widens the existing test review (reviewer agent, test-review mode, one round, inside the build's budget). No new agent or step is added, and it is not the tester or the architect (other option: the architect who wrote the design reviews the tests; affects AC-230.1).
- **A2** "Design rules" means every section of `design.md`, read whole, and not only its contract section. A test in a repo without a `design.md` is checked against its criterion and the other tests only (other option: only the contract and the decisions sections; affects AC-230.1, AC-230.2).
- **A3** Findings carry one of five fixed kinds (`fixture`, `contract`, `design`, `test pair`, `criterion`), recorded in the reviewed commit, so that the retro can count which kinds the review catches (other option: free-text findings with no kind, as today; affects AC-230.1, AC-230.3).
- **A4** Added tests are accepted without a record in Python only, the language of the platform repo and the Python templates, where the W47 refusals happened. Other languages are a follow-up (other option: every language `test-diff` judges, by matching whole test blocks; affects AC-230.4, AC-230.5, AC-230.6).
- **A5** An accepted addition is printed by `cplat spec test-diff` but not listed in the PR's "How this was built" block, like a `no assertion changed` edit (AC-205 A2) (other option: list the added tests in the PR; affects AC-230.4, AC-230.6).
- **A6** An added test must name an active criterion of a judged spec, so that every accepted test stays traceable, and it may name a criterion the file did not cover before (other option: only criteria the file already names, as AC-169.3 does for tightening; affects AC-230.4, AC-230.5).
- **A7** New non-autouse helpers and fixtures with new names are accepted together with added tests, because the frozen tests cannot reach them. An autouse fixture, a module-level marker, or a name the frozen version already refers to is refused, because each of these can change what an existing test does (other option: accept test functions only; affects AC-230.4, AC-230.5).
- **A8** The seeded-fixture check of AC-230.2 is the behaviour test of the review (spec 180: behaviour, not prompt wording) (other option: a benchmark-only measurement; affects AC-230.2).
- **A9** Priority P1: a person can answer each stop, so the platform stays usable (other option: P0; affects none).
- Decided by the user (2026-12-07, stop of spec-230.1): Approve removing the 6 stray "# interface:" markers (test_230_test_review.py lines 36,38,46,53,62; test_230_seed_eval.py:84) and marking the literal at test_230_test_review.py:60 with a marker? Answer: "Approved test changes: fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- Decided by the user (2026-12-07, stop of spec-230.1): test_230_added_tests.py:166 expects a refused pytestmark file to keep its old reason (type-only) after a test is added, which cannot hold with Contract 3; relax or drop that case? Answer: "Approved test changes (one answer for all three questions): fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- Decided by the user (2026-12-07, stop of spec-230.1): Update test_172_test_diff.py:114,122 and test_spec.py:730 to expect "added test file: ..." for a new test file in the fallback selection, since AC-230.6 supersedes that behaviour? Answer: "Approved test changes (one answer for all three questions): fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- Decided by the user (2026-12-08, stop of spec-230.2): Change the frozen assertion at test_230_seed_eval.py:54 from 7 to 8 as an approved test change? Answer: "Approved by the user (2026-12-08): correct the frozen test test_230_seed_eval.py:54 to assert the 8 named tests that its seed counts and design Contract 4 give, then continue the build."
- Decided by the user (2026-12-08, stop of spec-230.3): Change the assertion at tests/cplat/test_230_seed_eval.py:54 from 7 to 8 (a changed test is a changed spec)? Answer: "Approved by the user (2026-12-08): change the frozen test tests/cplat/test_230_seed_eval.py:54 from 7 to 8 named tests (seeds 1,1,1,2,1 plus 2 consistent = 8, as lines 51-52 and design Contract 4 say). No other assertion, the seed, the design and the criteria stay as they are."
- Decided by the user (2026-12-08, stop of spec-230.4): May the ship go on to the PR with AC-230.2 proven by the seeded-fixture tests and the real-reviewer benchmark run before the release? Answer: "The test-review benchmark ran (folder trusted) and failed: the session could not run cplat spec trace 903 --json because the fixture's .claude/settings.json (seeds/test-review.json) has no permissions. Add the template's permission rules (at least Bash(cplat *)) to the seed's .claude/settings.json, as the build sample repo has, then run cplat platform runs benchmark test-review --plugins plugins until it is done and record the run id in verification.md for AC-230.2."
- Decided by the user (2026-12-08, stop of spec-230.4): Or will you first trust the benchmark folder (cd <state dir>/benchmark/test-review && claude, accept, /exit) so the ship can run `cplat platform runs benchmark test-review --plugins plugins`? Answer: "Yes: the folder ~/.local/state/sdlc-foundry/runs/benchmark/test-review is trusted now. Run the benchmark in this ship, after the seed fix of answer 1, not later before the release."

## Notes for the architect

- AC-230.1 replaces AC-179.5. AC-179.6 (one tester round on the findings; unresolved ones are listed, not blocking) keeps applying to the widened findings.
- AC-048.2 ("any other change stops the build") has been narrowed by specs 160, 165, 179 and 205 without being superseded; AC-230.4 to AC-230.6 narrow it the same way.
- Today the frozen-file selection of spec 172 already ignores files created after the red-tests step. AC-230.6 matters only for the fallback selection.

## Open questions

None.

## Changelog

- 2026-12-03 created
- 2026-12-03 priority P1 proposed: P1: normal bug or feature
- 2026-12-06 approved
- 2026-12-06 building
- 2026-12-07 answer to the stop of spec-230.1 approved by the user: "Approved test changes: fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- 2026-12-07 answer to the stop of spec-230.1 approved by the user: "Approved test changes (one answer for all three questions): fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- 2026-12-07 answer to the stop of spec-230.1 approved by the user: "Approved test changes (one answer for all three questions): fix the 7 '# interface' marker rules-check failures in test_230_test_review.py and test_230_seed_eval.py; update test_172_test_diff.py:114,122 and test_spec.py:730 to the AC-230.6 wording ('added test file: ...' for a new test file; a deleted file stays 'new or deleted file'); change test_230_added_tests.py:166 to follow design Contract 3. The code, the design and the spec's criteria stay as they are."
- 2026-12-08 answer to the stop of spec-230.2 approved by the user: "Approved by the user (2026-12-08): correct the frozen test test_230_seed_eval.py:54 to assert the 8 named tests that its seed counts and design Contract 4 give, then continue the build."
- 2026-12-08 answer to the stop of spec-230.3 approved by the user: "Approved by the user (2026-12-08): change the frozen test tests/cplat/test_230_seed_eval.py:54 from 7 to 8 named tests (seeds 1,1,1,2,1 plus 2 consistent = 8, as lines 51-52 and design Contract 4 say). No other assertion, the seed, the design and the criteria stay as they are."
- 2026-12-08 answer to the stop of spec-230.4 approved by the user: "The test-review benchmark ran (folder trusted) and failed: the session could not run cplat spec trace 903 --json because the fixture's .claude/settings.json (seeds/test-review.json) has no permissions. Add the template's permission rules (at least Bash(cplat *)) to the seed's .claude/settings.json, as the build sample repo has, then run cplat platform runs benchmark test-review --plugins plugins until it is done and record the run id in verification.md for AC-230.2."
- 2026-12-08 answer to the stop of spec-230.4 approved by the user: "Yes: the folder ~/.local/state/sdlc-foundry/runs/benchmark/test-review is trusted now. Run the benchmark in this ship, after the seed fix of answer 1, not later before the release."
