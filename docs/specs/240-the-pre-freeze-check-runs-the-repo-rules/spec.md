---
spec_id: 240-the-pre-freeze-check-runs-the-repo-rules
title: The pre-freeze check runs the repo rules check over new acceptance tests
status: done
priority: P1
shape: platform
tracks: [1301]
---

# 240 — The pre-freeze check runs the repo rules check over new acceptance tests

## Problem

In the platform repo, acceptance tests passed the pre-freeze review and froze, and then failed `cplat platform rules check`. The causes were stray or missing `# interface:` marks (rules `stray-interface`, `short-interface`, `sentence-pin`, ADR-103), and a test that globs the changelog fragments without reading the released changelog (rule `changelog-glob`). Each such test broke 6 to 7 meta-tests at once (test_168, 180, 183, 186, 188, 211, 216). The break showed only after tasks had merged, when the test could no longer change, so the run stopped behind a frozen-test change. The 2026-W49 retro (#1280, proposal 2) counted four stray marks (1 h 01 min lost), a `changelog-glob` hit in an approved test (two runs), and seven rules-check failures in the frozen tests of spec 230 itself. The pre-freeze check of spec 230 compares tests with the criteria, the design and each other, but not with the repo's rules check, so these defects still freeze.

## Stories

As someone shipping the platform unattended, I want the repo rules check to run over the new acceptance tests before they freeze, so that a stray mark or a changelog glob goes back to the tester while the test can still change, and not to a person after the tasks have merged.

As the person reading the weekly retro, I want the rules findings at pre-freeze counted per run, so that I can see whether testers keep writing them and whether this check pays off.

**Repos:** sdlc-foundry (the platform; only the platform shape has the repo rules check).

This spec depends on spec 230 (pre-freeze acceptance-test check). It extends build Phase 1 as spec 230 leaves it and is built only after spec 230 has merged.

## Acceptance criteria

The rules check before the freeze.

- **AC-240.1** Given a build in a repo of shape `platform` whose red-tests step has committed acceptance tests, when the check that runs after each tester round (AC-205.6) runs and before the tests freeze (AC-169.1), then the repo rules check runs the four test-file rules (`sentence-pin`, `short-interface`, `stray-interface`, `changelog-glob`) over exactly the test files that the red-tests step added or changed since the build's base. It prints one line per finding as `rules: <rule> <file>:<line>: <fix>`, where `<fix>` is the fix the rule names (AC-240.7). It reports nothing for test files outside that set and nothing from the prompt and register checks.
- **AC-240.2** Given a fixture platform repo whose build added four test files with exactly one seeded problem each (an unmarked 4-word literal that occurs in a prompt, an `# interface:` mark with a 2-word reason, an `# interface:` mark on a line with no literal that occurs in a prompt, a test that globs the changelog fragments and never reads the released changelog), one clean added test file, and one unchanged test file with a `sentence-pin` problem, when the pre-freeze rules check of AC-240.1 runs, then it prints exactly four finding lines, one per seeded problem, each with its rule and file:line, and none for the clean file or the unchanged file.
- **AC-240.3** Given pre-freeze rules findings, when the build sends the tester its next round, then every finding goes to the tester in the same round as the red-check lines of AC-205.6, with its rule, file:line and fix, and no extra tester round is added. The check runs again after every tester round, including the test-review fix round of AC-179.6 as widened by AC-230.1. The tests freeze only at a commit where the red check exits 0 and the rules check reports no finding.
- **AC-240.4** Given a rules finding that is still present after the tester's 2nd round (the round limit of AC-205.6), when the build handles it, then the build escalates with cause `code` before the tests freeze and before any coder runs. The escalation names each remaining finding as `<rule> <file>:<line>`, and no `reviewed acceptance tests for` commit is made.
- **AC-240.5** Given up to 20 new or changed acceptance test files in the platform repo, when the pre-freeze rules check runs, then it finishes within 10 seconds and starts no test process (no pytest run, no meta-test).

Counting for the retro.

- **AC-240.6** Given a pre-freeze round with rules findings, when the build records the tester's metrics, then the tester's entry in the run record counts one event per finding, with the reason `rules finding`, the rule and the file. `cplat platform runs report --agents` counts these events in the tester's events and can list `rules finding <rule>` among the row's top causes (AC-089.13).

Messages and other shapes.

- **AC-240.7** Given a finding of each rule, when it is printed at pre-freeze, then its fix reads as follows. `sentence-pin`: the rule's own message, check structure or mark the literal `# interface: <reason>`. `short-interface`: give the `# interface:` reason 3 or more words. `stray-interface`: remove the mark, because no literal on that line or the line below occurs in a prompt. `changelog-glob`: the rule's own message, use the changelog entry helper it names.
- **AC-240.8** Given a build in a repo of any shape other than `platform`, when build Phase 1 runs, then no rules check runs, no `rules:` line is printed, no `rules finding` event is recorded, and the tests freeze exactly as before this spec. (guard)

## Non-goals

- Changing any rule of `cplat platform rules check`: what counts as a pin, a mark or a changelog glob, the 4-word and 3-word limits, the messages the full check prints.
- Amending spec 230 or its criteria. The test review, its finding kinds and AC-179.6 (unresolved review findings are listed, not blocking) stay as spec 230 defines them. Rules findings are a separate, mechanical check.
- Running the full rules check (prompt classes, register, byte baseline, links) or the meta-tests before the freeze. Those stay in the coders' task runs and CI.
- Finding a pin that only a later task creates (a test literal that a task's prompt change later writes into a prompt). Today's full check after the merge still catches it.
- The rules check in other shapes, or over test files in languages other than Python. No other shape has the rule register.

## Assumptions

- **A1** This spec builds on spec 230 and applies to build Phase 1 as spec 230 leaves it. It is planned and built only after spec 230 has merged, and it does not change spec 230 (other option: amend spec 230; affects all criteria).
- **A2** Only shape `platform` has the repo rules check. The rule register exists only in this repo, and no template ships it, so every other shape is unaffected (other option: a rules check for consumer repos; affects AC-240.1, AC-240.8).
- **A3** The set judged is the test files that the red-tests step added or changed since the build's base (also by the test-review fix round), each judged whole. Files already on `main` passed the full check in CI, so a finding in a changed file is new (other option: judge only the changed lines; affects AC-240.1, AC-240.2).
- **A4** Only the four rules about test files run at pre-freeze. Prompt, register, byte and link findings belong to the tasks that change prompts, and they never block a freeze (other option: run the full check and report only the findings in test files; affects AC-240.1, AC-240.5).
- **A5** `sentence-pin` and `stray-interface` compare with the prompts as they stand at the pre-freeze commit. A mark for wording that a later task will add is reported as stray, and the tester checks structure instead (ADR-103) (other option: skip `stray-interface` at pre-freeze; affects AC-240.1, AC-240.7).
- **A6** Rules findings share the 2 tester rounds of the red check (AC-205.6): they travel in the same message, with no round of their own (other option: 2 separate rounds for rules findings; affects AC-240.3, AC-240.4).
- **A7** A remaining finding escalates with cause `code` and not `decision`. Each rule names its fix, so there is nothing for a person to choose. The red check escalates the same way (AC-205.6), and the stop hook gives red evidence the cause `code` (other option: `decision`, so that a person rules on a disputed pin; affects AC-240.4).
- **A8** The bound is 10 seconds for up to 20 test files, with no test process, because the check only reads the prompts and parses the named files (other option: no time bound, only "no test run"; affects AC-240.5).
- **A9** Findings are counted as tester events with the new reason `rules finding`, next to `untraced` and `wrong failure` (AC-089.8), so the retro's agent report shows them with no new column (other option: a `rules findings: <n>` line in the reviewed commit; affects AC-240.6).
- **A10** The fixes for `short-interface` and `stray-interface` are worded at pre-freeze, because the rules' own messages name the problem and no fix. The full check's messages stay unchanged (other option: change the rules' messages, which the non-goals exclude; affects AC-240.7).

## Notes for the architect

- Today `--only` on `cplat platform rules check` skips the test-pin and changelog-glob scans, so the rules check has no existing scoped mode for test files.
- AC-240.3 adds one condition to the freeze of AC-205.6 ("freeze only where the check exits 0") without changing it. It does not touch AC-230.1's "no finding, freeze at once": by the time of the review, the rules check is already clean.
- ADR-136 (reader page readability) does not bear on this spec.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-07 created
- 2026-12-07 priority P1 given by you
- 2026-12-08 approved
- 2026-12-11 building
- 2026-12-11 done
