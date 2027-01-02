---
spec_id: 239-unattended-runs-record-a-deferred
title: Unattended runs record a deferred approval when they fix a defective frozen acceptance test
status: done
priority: P1
shape: platform
tracks: [1300]
---

# 239 — Unattended runs record a deferred approval when they fix a defective frozen acceptance test

## Problem

In the weekly retro 2026-W49 (#1280, proposal 1), most decision escalations were unattended runs that had built correct code but stopped because an approved, frozen acceptance test had a defect. Examples: a test asserting a value no code can produce (the default repo comes from another source), an interface-mark or changelog-glob defect whose fix is a helper call with the assertions unchanged, and two tests that failed on test defects, not on the code. Only the user's own session may run `cplat spec test-diff --approve`; an unattended session is refused (#983), and an answer from the shipping session or the system ship coordinator is not accepted either. Each of these runs sat idle for 1 to 3 hours (specs 227, 228, 233, 235, 236 and 238). The existing harness-fix path (spec 165, `--tighten`) covers only files that define no test and type-only changes, so a fix inside a test file that keeps every assertion still waits for a person.

## Stories

As someone shipping unattended, I want a run to fix a defective frozen acceptance test itself when code can check that the fix weakens nothing, so that a correct build does not sit idle for hours waiting for my approval.

As the coordinator of a system ship (or the session that started a ship), I want the answer I give to a refused test change to let the run apply that change, so that I can settle the stop without the user's own session.

As the user, I want every such change recorded as a deferred approval, listed in the PR, that I confirm or revert later with one command, so that no change to my acceptance tests goes unseen.

As the platform maintainer reading the retro, I want deferred approvals counted, so that I can track their share and see whether the rules are too loose or too tight.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat`, the build and ship commands and the run store).

## Acceptance criteria

Recording a deferred approval.

- **AC-239.1** Given an unattended session (a `cplat headless` session or a unit session) and a frozen acceptance test file whose `cplat spec test-diff` result is `changed — <reason>`, when `cplat spec test-diff --defer <file>... --task <task> --reason '<the defect>'` runs and, compared with the file's last accepted content (the content last approved by the user, tightened or deferred for this red commit, else the frozen red-tests commit), every test of that content is still defined under its name, the set of criterion ids is identical, no skip or xfail marker or call is added, and the assertion lines (each assertion statement, trimmed, with its continuation lines) are identical as a multiset, so that only other lines differ (setup, fixtures, test parameters, how input is read, interface marks, helper calls), then the command prints `<file>: deferred approval recorded (rule: assertions kept)` and exits 0. A later `cplat spec test-diff` reports the file as `deferred approval (rule: assertions kept): <reason>` and passes while the file keeps that exact content; any further change is judged again.
- **AC-239.2** Given an unattended run that escalated with cause `decision` because `cplat spec test-diff` refused a file, and that was resumed with an answer (`cplat component ship start --detach --answer '<text>'` from the shipping session, or `cplat system ship repo resume <repo> --answer '<text>'` from the system ship), when `cplat spec test-diff --defer <that file> --task <task> --reason '<the defect>'` runs in the resumed run and, compared with the last accepted content, every test is still defined under its name, the set of criterion ids is identical, no skip or xfail is added and the number of assertion statements is not lower, then assertion lines may differ and the command prints `<file>: deferred approval recorded (rule: answer)` and exits 0, with the answer text stored in the record. A file the refused escalation did not name, or a run with no recorded answer, is judged by AC-239.1 alone.
- **AC-239.3** Given `cplat spec test-diff --defer <file>` whose change neither AC-239.1 nor AC-239.2 accepts, when it runs, then the file is refused with the first reason that applies, in this order: `new or deleted file`, `test removed or renamed: <names>`, `criterion ids changed: <ids>`, `adds a skip`, `fewer assertions (<a> before, <b> now)`, `assertion lines changed (no answer names this file)`; nothing is recorded for that file and the command exits 1, so that the build reverts the change and escalates with cause `decision` as today, now with a suggested answer that states the proposed test change. `--defer` without `--reason` or without files exits 2. `--defer` in a session that is not unattended exits 1 with `the user is present: approve with --approve` and records nothing.
- **AC-239.4** Given a run in which at least one deferred approval was recorded, when its run record is read, then it holds one `deferred_test_approvals` entry per file with `file`, `task`, `rule` (`assertions kept` or `answer`), `reason`, `answer` (empty for `assertions kept`), `diff` (a summary `+<added>/-<removed> lines; tests changed: <names>; assertion lines changed: <n>`), the red commit, the content's sha256, `status: pending` and the time; and the PR the run opens has a section `Deferred test approvals` listing each entry with its file, task, rule, reason, diff summary and the two commands of AC-239.6 and AC-239.7 to settle it.
- **AC-239.5** Given a build with at least one deferred approval, when the reviewer runs in Phase 4, then it gets each entry as `DEFERRED: <file> — <rule> — <reason>`, and a deferred change that makes a test of its criterion check less than before (a looser comparison, an assertion that can no longer fail, fixture data that no longer reaches the asserted behaviour) is a `NOT MET` item marked `DEFERRED LOOSER`; the build then restores the file's last accepted content, marks the entry `reverted` and escalates with cause `decision` naming the file and the finding. A deferred approval the reviewer does not flag is listed in `verification.md`.
- **AC-239.6** Given a pending deferred approval, when the user runs `cplat spec deferred confirm <spec> <file> --reason '<the user's words>'` in their own session, then the entry's status becomes `confirmed` with the reason and time, the file's content is also recorded as approved by the user for that red commit, and a comment `deferred test approval confirmed: <file> — <reason>` is posted on the run's PR (open or merged). `cplat spec deferred <spec>` lists every entry of the spec with its status. The same command in an unattended session exits 1 with `only the user confirms a deferred approval` and changes nothing; an unknown spec or a file with no pending entry exits 1 naming it.
- **AC-239.7** Given a pending deferred approval, when the user runs `cplat spec deferred revert <spec> <file>` in their own session, then the file gets its last accepted content back from before the deferred change: as a commit on the feature branch when the run's PR is still open (and pushed), or as a new branch from the default branch with a pull request titled `test(<spec>): revert deferred change to <file>` when the PR is merged; the entry's status becomes `reverted` and a comment naming the commit or new PR is posted on the run's PR. In an unattended session it exits 1 like AC-239.6.
- **AC-239.8** Given a run whose PR has pending deferred approvals and every reported check passed, when `cplat component ship land` runs, then it merges as without them (they do not block the merge) and prints `merged with <n> pending deferred test approval(s): confirm or revert with cplat spec deferred <spec>`; a ship started with `--no-merge` stays unmerged as before.
- **AC-239.9** Given runs over a report window, when `cplat platform runs report` runs, then it prints `deferred test approvals: <n> (assertions kept <a>, answer <b>; confirmed <c>, reverted <r>, pending <p>)` and `deferred share of frozen-test changes: <x> %`, the deferred approvals divided by the deferred approvals plus the escalations on a refused test diff in the window (`--json`: key `deferred_test_approvals` with these counts and `deferred_share`, `null` when both counts are 0).
- **AC-239.10** Given an unattended session, when `cplat spec test-diff --approve <file>` runs, then it is still refused with exit 1 and nothing is recorded; and `--tighten` and the type-only and helper paths keep their behaviour. (guard)

## Non-goals

- Changing spec 230's pre-freeze review of acceptance tests or its added-tests path in `test-diff`.
- Any automatic approval of a spec change: criteria, assumptions and the spec's status stay the user's.
- Letting an unattended session use `--approve`, or a deferred approval stand in for the user's approval after the user reverted it.
- Accepting a test that was removed, renamed or newly skipped, a dropped criterion id, or fewer assertions, under any rule.
- A mechanical proof that a changed assertion is not looser: the reviewer judges that (AC-239.5).
- Deferred approvals in attended builds, where the user approves directly.
- Synchronising deferred approvals between machines: `cplat spec deferred` reads the run store of the machine that ran the build; the PR section is the record everywhere else.

## Assumptions

- **A1** A pending deferred approval does not block the merge, because the merge already needs every check green, the reviewer's verification and the PR section; blocking would move the hours of idle time from the build to the land phase, and `--no-merge` stays for whoever wants to read first (other option: block the land until confirmed; affects AC-239.8).
- **A2** Two rules only: `assertions kept` (assertion lines identical as a multiset; tests may get new parameters, fixtures and setup) and `answer` (an answer of the coordinator or shipping session to the escalation that named the file, assertion lines may change but not drop in number) (other option: also accept changed assertion values without an answer; affects AC-239.1, AC-239.2, AC-239.3).
- **A3** A changed test definition line (new fixture parameters) is allowed under `assertions kept`, unlike the type-only path, because fixing how a test gets its input is the commonest defect (other option: definition lines unchanged too; affects AC-239.1).
- **A4** The comparison base is the last accepted content (approved, tightened or deferred), as `--tighten` does since #987, so that a second fix to the same file is judged against the first (other option: always the frozen red-tests commit; affects AC-239.1, AC-239.2).
- **A5** `--defer` works only in unattended sessions; in an attended session the user is present and approves with `--approve` (other option: allow it everywhere; affects AC-239.3).
- **A6** A refused `--defer` escalates with cause `decision` as today, but with a suggested answer stating the proposed change, so that the system ship's automatic resume of a decision with a suggested answer can settle it (other option: no suggested answer, as #983 prescribes today; affects AC-239.3, AC-239.2).
- **A7** Confirm also records the content as approved by the user, so that later `test-diff` runs treat it like any user approval (other option: keep the two records apart; affects AC-239.6).
- **A8** Revert after the merge opens a new pull request rather than committing to the default branch, because agents and commands never push to it (ADR-028) (other option: only print the commands; affects AC-239.7).
- **A9** No limit on the number of deferred approvals per run; the report's share (AC-239.9) shows whether one is needed (other option: at most 3 per run, then escalate; affects AC-239.1, AC-239.2, AC-239.9).
- **A10** The share's denominator is deferred approvals plus escalations on a refused test diff in the same window (other option: all runs that changed a frozen test, including approvals in attended runs; affects AC-239.9).
- Decided by the user (2026-12-09, stop of spec-239.1): verification unit of spec 239 cannot get a green test-fast: 3 runs (one alone) gave up after the 9 min cap (exit 124), different tests still running each time, machine load ~18; earlier log showed 11 F marks with no summary so real failures are not ruled out. Needs a quieter machine or a longer cap, then rerun the unit
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 9d12cc1f, 2 commits behind origin/main: fixes merged since are not in this run. Answer: "The machine is quiet now (load ~3); rerun the verification test-fast and go on. If tests really fail, fix them as usual."

## Notes for the architect

- This narrows the hard rule in the build's test-approval reference ("only the user approves … attended or not") and the #983 refusal text ("escalate with cause decision and no suggested answer"); both need their register entries (spec 168) updated, and the decision is worth an ADR (deferred approval as a recorded, checkable exception).
- The harness-fix paragraph of the tighten reference and ship's `pr` phase are where `changed —` lines now go to `--defer` in an unattended session before reverting and escalating.
- The PR section can sit next to the existing "How this was built" decisions, which already list `approved_test_diffs`; the run's escalation and its answer are already in the ship state and the resume commands.
- Spec 230 (approved, not built) adds the added-tests path; this spec does not change it and must not conflict when both land.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-07 created
- 2026-12-07 priority P1 given by you
- 2026-12-07 A1 confirmed by the maintainer: a pending deferred approval does not block the merge
- 2026-12-07 approved
- 2026-12-09 building
- 2026-12-09 answer to the stop of spec-239.1 approved by the user: "The machine is quiet now (load ~3); rerun the verification test-fast and go on. If tests really fail, fix them as usual."
- 2026-12-10 done
- 2026-12-27 AC-239.3's revert-and-escalate of a refused --defer is narrowed by AC-269.1: with an independent review verdict wrong the run records a correction instead; its refusal reasons and exit codes stay
- 2026-12-29 AC-239.3's criterion-ids refusal is narrowed by AC-275.1 and AC-275.2: a one-to-one retag an approved spec on the default branch records, or the person's recorded answer settles, is applied as a deferred approval; its refusal reasons, order and exit codes stay
- 2026-12-31 AC-296.3 adds the person's content-bound approve through cplat dispatch answer next to --approve; AC-239.3's refusal reasons and exit codes stay
