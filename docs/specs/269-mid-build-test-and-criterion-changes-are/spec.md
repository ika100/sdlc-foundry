---
spec_id: 269-mid-build-test-and-criterion-changes-are
title: Mid-build test and criterion changes are approved once
status: done
priority: P1
shape: platform
tracks: [1596, 1595, 1567]
explored: true
---

# 269 — Mid-build test and criterion changes are approved once

## Problem

Acceptance tests freeze before the code is built. When a frozen test cannot pass against the design, against existing code or against a `main` that moved, an unattended build commits the task, does not mark it done and waits for a person, one task at a time. In week 2026-W51 that happened about ten times (specs 247, 254, 255, 257, 259), each wait 1 to 5 hours, and again on 2026-12-22 for spec 265 (three tests, one expecting three decimals where an older pinned rule rounds to cents). When a build has to amend or strike an approved criterion, often one of an older spec that the new spec supersedes, nobody is asked at that moment: `cplat component ship pr` refuses at the very end ("the branch changed approved criteria without a new approval"), three times in W51 with waits of 1 to 5.5 hours. Specs shipping in parallel also break each other's frozen tests when `main` moves (a renamed template folder, a sentence of an older criterion that became untrue) without any change to what a test checks. The person wants one decision per spec, not one stop per task.

## Stories

As someone shipping unattended, I want a frozen acceptance test that an independent review confirms is wrong to be corrected by the tester while the build goes on, so that a correct build does not sit idle for hours on a test defect.

As someone shipping unattended, I want a needed change to an older spec's criterion recorded when it is committed and shown to me once with the other changes, and a change to what this spec delivers asked right away, so that I am neither surprised at the PR nor asked too late.

As someone shipping specs in parallel, I want a test that only follows a path renamed on `main` to pass without my approval, so that parallel specs do not stop each other.

As the person who owns the spec, I want every correction listed in one approval before the merge, answered item by item, so that no change to my contract lands unseen, even in runs that would otherwise merge on green CI without me.

As the platform maintainer reading the retro, I want each correction counted by kind, so that a later spec can strengthen the pre-freeze review where the data points.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat`, the build and ship commands, the run store and the dispatcher).

## Acceptance criteria

A frozen test that is wrong.

- **AC-269.1** Given a build (unattended or attended) in which a task's code fails a frozen acceptance test and a review by an agent that is neither the task's coder nor the test's tester has recorded the verdict `wrong` for that file with a kind (`design`: contradicts the design; `existing`: contradicts existing code or an older test; `main-moved`: `main` moved under it) and a finding naming the criterion, when the tester has corrected the file and `cplat spec test-diff --correct <file> --task <task> --kind <kind> --reason '<reason>'` runs, then the command prints `<file>: correction recorded (<kind>), pending the person's approval before the merge` and exits 0, the build does not escalate and goes on with its next task, and a later `cplat spec test-diff` reports the file as `pending correction (<kind>): <reason>` and passes while the file keeps that exact content.
- **AC-269.2** Given `cplat spec test-diff --correct <file>`, when no review verdict `wrong` for that file is recorded in the run, then it exits 1 with `<file>: no independent review confirms this test is wrong` and records nothing; when the change removes or renames a test, changes the set of criterion ids, adds a skip or xfail, or lowers the number of assertions, then it exits 1 with the first such reason in the wording of AC-239.3 and records nothing; a kind outside `design`, `existing`, `main-moved`, or a missing `--reason`, exits 2. Given a review verdict `right` for the file, the test stays as frozen, nothing is recorded and the task follows today's path.

Changes because another spec or `main` moved.

- **AC-269.3** Given a task commit that changes active criteria of another approved spec (struck as superseded by a criterion not named with `(replaces …)` at approval, or a sentence that became untrue), when the check at the end of that task runs, then an unrecorded change is reported right then in the form of today's PR-gate line and the task is not done; after `cplat spec corrections add <spec> --follows <spec|PR> --reason '<reason>'` records it, the check prints `<spec>: criteria change follows <spec|PR>: pending the person's approval before the merge` and the build goes on. A `--follows` naming a spec that is not approved or later on `main`, or a pull request that is not merged, exits 1 naming it and records nothing.
- **AC-269.4** Given a task commit that changes active criteria of the spec being built, when the check at the end of that task runs, then the build stops right then: the run escalates with cause `decision` and exactly one question that names the criterion id, its old and new text and the reason, no further task starts, and the change does not join the approval of AC-269.6.
- **AC-269.5** Given a frozen acceptance test whose only differences from its last accepted content are path strings, where each old path is absent on current `main`, the new path exists on `main` and `main`'s history records the rename of the old path to the new one, when `cplat spec test-diff` runs, then the file passes with `path renamed on main: <old> -> <new>` and exit 0, without any approval, and the PR lists it under `Paths renamed on main`. Any other test change made because `main` moved needs `--correct --kind main-moved --follows <spec|PR>` and joins the approval.

The one approval before the merge.

- **AC-269.6** Given a run with recorded corrections, when it opens its PR, then the run record holds one `spec_corrections` entry per item with an id `C<n>`, the file, the kind, the old and new assertion lines (for a criterion: the old and new criterion text), the reason, `follows`, the review finding, the task, `status: pending` and the time; `cplat spec corrections <spec>` lists them (`--json` too); and the PR has a section `Spec changes awaiting approval` listing each item with its id, file, old and new text and reason. `cplat component ship pr` opens the PR when every changed approved criterion is a recorded item, and still refuses an unrecorded one as today.
- **AC-269.7** Given a run whose PR has at least one pending item and every reported check green, when `cplat component ship land` runs, then it merges nothing, whatever `gates.approve_specs` says (`human`, `self` or `land`), leaves the PR open, prints `waiting for the person: <n> spec change(s) of <spec> need approval before the merge`, and the unit ends escalated with cause `decision` and one question per item (key `C<n>`, suggested answer `approve`), shown by `cplat needs` as one `escalation` need. An attended `/component:ship` asks the person the same list in one go instead.
- **AC-269.8** Given a pending item, when the person answers `cplat dispatch answer <item> --question C<n> --answer 'approve'` or runs `cplat spec corrections approve <spec> C<n>`, then the item becomes `approved`: a test's content is recorded as approved by the user, and a criterion change adds the line `- <date> approved: <ids> follow <spec|PR> (spec <this spec>)` to the changed spec's Changelog, so that the PR gate passes it. Once no item is pending the unit lands and merges on green as usual. An answer that starts with neither `approve` nor `reject` leaves the item pending and exits 1 naming both forms; an approve or reject from an unattended session exits 1 with `only the person approves spec changes` and changes nothing.
- **AC-269.9** Given a pending item, when the person answers `reject: <reason>` (or runs `cplat spec corrections reject <spec> C<n> --reason '<reason>'`), then the test file goes back to its frozen (last accepted) content, or the criterion text goes back to its approved text, in a commit pushed to the PR branch; the item becomes `rejected`; approved items stay approved; and the item's task is reopened and built once more with the person's reason given to the coder, then verified and landed again. If that rebuild still cannot pass, the run escalates with cause `decision` naming the file and does not record a second correction for it.

Counting and what stays.

- **AC-269.10** Given runs over a report window, when `cplat platform runs report` runs, then it prints `spec corrections: <n> (design <a>, existing <b>, main moved <c>; approved <x>, rejected <y>, pending <z>; paths renamed on main <r>)` (`--json`: key `spec_corrections` with these counts), and the weekly retro issue shows the same line for its week.
- **AC-269.11** Given a build, when it changes approved criteria without recording them, or removes a criterion that a `(replaces …)` marker named at approval, or runs `cplat spec test-diff --approve` in an unattended session, or records a deferred approval by the rules of AC-239.1 or AC-239.2, then the PR gate refuses, passes, `--approve` is refused and the deferred approval neither blocks the merge nor joins the approval, all as before. (guard)

## Non-goals

- Changing the pre-freeze test review (specs 179, 230): its findings, its one tester round and its non-blocking result stay.
- Any automatic approval: every item waits for the person, also with `gates.approve_specs: self` or `land`.
- Asking the end approval for a change to the spec's own criteria: that stops at once (AC-269.4).
- Changing the deferred approval rules of spec 239 (`assertions kept`, `answer`) or AC-239.8.
- A web console view; the approval runs through the terminal, the PR text and dispatcher needs.
- Detecting renames that `main`'s history does not record as renames.

## Assumptions

- **A1** The pre-freeze review is not changed in this spec; each correction records its kind (contradicts design, contradicts existing code or an older test, main moved) and the weekly retro shows the counts, so that a later spec strengthens the review from that data (affects AC-269.1, AC-269.10) (decided in explore).
- **A2** Who classifies a criterion change is decided by code: a change to another approved spec is "follows another spec"; a change to the spec being built is "changes what this spec delivers" and stops at once (other option: the agent names the kind and the reviewer checks it; affects AC-269.3, AC-269.4).
- **A3** The three kinds are spelled `design`, `existing` and `main-moved` on the command line (other option: longer names such as `contradicts-design`; affects AC-269.1, AC-269.2, AC-269.10).
- **A4** A correction keeps the refusals of ADR-152 (removed or renamed test, changed criterion ids, added skip, fewer assertions) even with a review verdict, so that a correction can change what a test expects but never drop a check (other option: allow fewer assertions with the review's finding; affects AC-269.2).
- **A5** The end approval reuses the `escalation` need with one question per item and `cplat dispatch answer --question`, so no new need kind enters the public `cplat needs --json` output of spec 263 (other option: a new need kind `corrections`; affects AC-269.7, AC-269.8).
- **A6** An answer is `approve` or `reject: <reason>`; anything else leaves the item pending (other option: any answer other than `approve` rejects; affects AC-269.8, AC-269.9).
- **A7** Only the person approves or rejects: an unattended session, including a system ship coordinator, is refused, unlike the `answer` rule of AC-239.2 (other option: accept the coordinator's answer as in spec 239; affects AC-269.8, AC-269.9).
- **A8** Deferred approvals by the spec 239 rules stay outside the end approval and keep AC-239.8, because they change no assertion (other option: list them in the same approval and block the merge; affects AC-269.11).
- **A9** A rejected item's task is rebuilt once; the rebuild and its second verification count toward the unit's existing budget (other option: a separate allowance; affects AC-269.9).
- **A10** An attended `/component:build` session without a ship collects the same items and asks the person once when the build ends; `--approve` stays available there at any time (other option: attended builds keep asking per test as today; affects AC-269.1, AC-269.7).
- **A11** A path-rename change is counted under `paths renamed on main` and needs no approval; it is listed in the PR only (other option: count it as a `main-moved` correction; affects AC-269.5, AC-269.10).
- Decided by the user (2026-12-23, stop of spec-269.1): Frozen tests read st['escalated']['cause'] but the state has escalated as a string and cause as st['cause'] (design.md says escalate changes nothing else). How does the build go on? Answer: "The person approved correcting both lines to st['cause'] (2026-12-23): done, recorded with spec test-diff --approve and committed. test_269_land.py passes (9). Mark t6 done and go on with t7; the other failures in test_269_task_done.py belong to t7."
- Decided by the user (2026-12-26, stop of spec-269.3): May support_269.main_moves commit or clean the tree before `git checkout main` so test_269_correct.py:224 (AC-269.5) can run? Answer: "Approved by the person on 2026-12-26 and done: the two defective tests are repaired and committed on the branch (support_269.main_moves keeps an uncommitted test change; test_269_settle.py fills APPROVED_LINE with replace). The approval for tests/cplat/test_269_settle.py is recorded with cplat spec test-diff --approve. test_269_correct.py is unchanged. Both files pass. Mark t7 done and go on with t8 and t9."

## Notes for the architect

- The reviewer that confirms a test is wrong is neither the coder that failed on it nor the tester that wrote it.
- AC-269.1 and AC-269.2 narrow the clause of AC-239.3 that a refused `--defer` "reverts the change and escalates with cause `decision`": with a review verdict `wrong` the run records a correction instead. AC-239.3's refusal reasons and exit codes stay, so it is not struck; this is recorded in plain words, as spec 266 did for AC-171.6. A Changelog line in spec 239 naming AC-269.1 would make it visible there.
- The hard rule of the build's test-approval reference ("only the user approves … record it, then go on") and the PR-gate hint ("a criterion change needs `/component:spec --amend`") change wording; both need register entries (spec 168). ADR-152 (Proposed) covers deferred approvals only; the reviewed correction held for one approval before the merge is worth its own ADR.
- The end-of-task check for changed criteria already exists as the freeze gate and red-check finding (#1512); AC-269.3 runs it after each task commit instead of only at freeze and PR.
- Spec 266 (approved) sends a conflicting PR back to build; a rejected item (AC-269.9) is a similar return to build on the same PR.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-22 created
- 2026-12-22 priority P1 proposed: P1: normal bug or feature
- 2026-12-22 approved
- 2026-12-23 building
- 2026-12-23 answer to the stop of spec-269.1 approved by the user: "The person approved correcting both lines to st['cause'] (2026-12-23): done, recorded with spec test-diff --approve and committed. test_269_land.py passes (9). Mark t6 done and go on with t7; the other failures in test_269_task_done.py belong to t7."
- 2026-12-26 answer to the stop of spec-269.3 approved by the user: "Approved by the person on 2026-12-26 and done: the two defective tests are repaired and committed on the branch (support_269.main_moves keeps an uncommitted test change; test_269_settle.py fills APPROVED_LINE with replace). The approval for tests/cplat/test_269_settle.py is recorded with cplat spec test-diff --approve. test_269_correct.py is unchanged. Both files pass. Mark t7 done and go on with t8 and t9."
- 2026-12-27 done
- 2026-12-27 back to building: re-plan after a land conflict (spec 266)
- 2026-12-27 done
