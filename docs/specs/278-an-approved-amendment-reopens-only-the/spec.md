---
spec_id: 278-an-approved-amendment-reopens-only-the
title: An approved amendment reopens only the tasks it touches
status: approved
priority: P2
shape: platform
tracks: [1659]
---

# 278 — An approved amendment reopens only the tasks it touches

## Problem

When an approved amendment changes the criteria of a planned spec, `cplat spec approve` sets the whole plan aside. The spec is then planned again, every task is built again and the verification runs again, however small the change is. On 2026-12-23 one criterion of spec 247 changed (AC-247.9), which one of its 12 done tasks covers; the other 11 were only kept because a person restored the plan and edited it by hand. The acceptance tests have the opposite gap: their step stays done after an amendment, so nothing sends the frozen test of a changed criterion back to the tester. Specs that are already `done` have a third problem: when a later fix amends their criteria, `cplat spec check` fails because the plan was written for the earlier criteria or no task covers the new one (specs 255 and 186, 2026-12-26).

## Stories

As someone shipping a spec, I want an approved amendment to reopen only the tasks and tests of the criteria it changed, so that finished work is neither planned nor built twice.

As the person who amends a finished spec, I want to say that the change is already built, so that the spec is right again without a rebuild and without editing the plan by hand.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat` and the plugins).

## Acceptance criteria

In all criteria, a criterion is *changed* when its id is active before and after the amendment and its text differs in more than whitespace, *new* when its id was not there before, and *struck* when it is withdrawn. "Before" is the text the plan was written for.

What the approval does.

- **AC-278.1** Given a planned spec with 12 done tasks and an amendment that changes one criterion covered by one of them (`t9`), when `cplat spec approve <id>` runs, then the plan stays in place, only `t9` loses its done mark, the other 11 tasks stay done with their commits unchanged, and the output has the line `plan kept: reopened t9 (AC-<NNN>.<n> changed); 11 of 12 done tasks stay done`. With several changed criteria, every task that covers at least one of them is reopened and named. `--json` gives the same as `reopened` (task ids), `uncovered` (criterion ids) and `plan_aside: null`.
- **AC-278.2** Given an amendment that strikes a criterion, when it is approved, then the tasks that covered it are reopened so that its behaviour is taken out, the struck id is gone from the `covers` of every task, and the output names them as in AC-278.1 with `struck` instead of `changed`. A criterion struck as `superseded by` a criterion of another spec reopens no task.
- **AC-278.3** Given an amendment after which a new criterion is covered by no task, when it is approved, then the plan stays in place and the output has the line `AC-<NNN>.<n> has no task yet: the architect adds it to the plan`. While the spec is `approved`, `cplat spec check` prints that line and exits 0; once it is `building`, the uncovered criterion is an error as today.
- **AC-278.4** Given an amendment, when at least one of these holds, then its approval sets the whole plan aside as today and the output adds the reason: (a) the changed and struck criteria together are more than half of the criteria active before, or the new ones are; (b) no task is done; (c) the plan has an error the amendment did not cause; (d) the earlier criteria text cannot be found; (e) the person ran `cplat spec approve <id> --replan`.

What is planned, tested and built again.

- **AC-278.5** Given a kept plan with a changed, struck or new criterion, when the build or ship goes on, then the architect runs in re-plan mode without asking the person. Its plan is accepted only if every done task is unchanged and it changes nothing but the open tasks (their title, description, `files`, `covers`, `depends_on`, `parallel_safe`), added tasks and the design. It may reopen a done task only to give it a new criterion. When the architect reports a BLOCKER or its plan is refused twice, the whole plan is set aside as in AC-278.4 with that reason, and the run goes on with a full re-plan instead of stopping.
- **AC-278.6** Given an accepted re-plan and frozen acceptance tests, when the test step runs again, then the tester gets only the changed, struck and new criteria. Tests of a changed or new criterion are written or corrected, must fail before the code unless it is a `(guard)`, pass the test review and are frozen again; tests that name only struck criteria are removed. A changed criterion's test that already checks the new text may stay when the test review confirms it, and a task left with only such criteria is marked done again without a coder. A change to a test that names only unchanged criteria is refused as a changed frozen test, also when it is in the same file.
- **AC-278.7** Given reopened and added tasks, when they are built, then only they are built, and afterwards the verification covers every active criterion of the spec, not only the changed ones. A verification written for the earlier criteria does not count: `cplat spec set-status <id> done` is refused until a new one passes. If the spec was `done` and its pull request merged, the work starts from current `main` and lands with a new pull request.

A finished spec whose change is already built.

- **AC-278.8** Given an amendment of a `done` spec whose change another issue, pull request or spec builds, when the person runs `cplat spec approve <id> --built-by <#number|spec>`, then no task is reopened, the plan records the changed and new criteria as built by that reference, `cplat spec check` passes without a hand edit, and only the full verification is left before the spec is `done` again. When a changed or new criterion is named by no test, it exits 1 with `<id>: no test names AC-<NNN>.<n>` and changes nothing; in an unattended session it exits 1 with `only the person can say that a change is already built`. A criterion change of another spec approved through AC-269.8 is recorded in that spec's plan the same way, and that spec keeps its status.

What stays.

- **AC-278.9** Given an amendment that leaves the criteria as they are (problem, assumptions, notes), when it is approved, then the plan and all done marks stay and nothing is reopened; given a re-plan after a merge conflict or a land conflict, then its own limits hold (AC-094.3, AC-266.2) and it may still not add a task or change `covers`; given criteria edited in a `done` spec without an approval, then `cplat spec check` still fails. (guard)

## Non-goals

- Changing who approves an amendment, or when a build must stop for one. Spec 269 decides that: a frozen test that is wrong while the criterion stays (AC-269.1), a criterion of another spec that must follow (AC-269.3) and a change to the spec's own criteria in the middle of a build (AC-269.4). This spec starts at the approval that follows AC-269.4.
- Reopening tasks because of a conflict with `main` (spec 266).
- Judging how much a change of wording matters; the test review decides whether a test still fits.
- System specs and their plans across repos.
- Repairing plans that were set aside before this spec ships.

## Assumptions

- **A1** The limit for a full re-plan is more than half of the criteria, counted separately for changed plus struck and for new ones, because a behaviour change is written as one struck and one new criterion and must not count twice (other option: more than half of the tasks reopened; that would re-plan spec 255 in full for its AC-255.4 alone, which 6 of 10 tasks cover; affects AC-278.4).
- **A2** The verification always runs in full, as after a land conflict (AC-266.3), because a reopened task can break what a done task built (other option: only the criteria of reopened tasks; affects AC-278.7).
- **A3** Done tasks that depend on a reopened task stay done; the full verification finds what breaks (other option: reopen all dependents too; affects AC-278.1, AC-278.5).
- **A4** Striking a criterion reopens its tasks, so that withdrawn behaviour leaves the code (other option: reopen nothing and leave the code untested; affects AC-278.2).
- **A5** The architect runs for every kept plan with a criteria change, also when each changed criterion already has a task, because the task's files and description were written for the old text (other option: only for new criteria, as issue #1659 proposes; affects AC-278.5).
- **A6** A failed partial re-plan falls back to a full re-plan instead of asking the person, because the criteria are already approved and this is today's behaviour (other option: stop with cause `decision`, as AC-266.4 does; affects AC-278.5).
- **A7** An uncovered new criterion is no check error while the spec is only `approved`, because the approval lands on `main` before the architect runs and would turn its CI red (other option: an error at once; affects AC-278.3).
- **A8** `--built-by` relies on the person's word, a test for each criterion and the full verification; it does not require the named pull request to be merged, because the amendment often lands in that same pull request (other option: merged references only; affects AC-278.8).

## Notes for the architect

- Spec 266's re-plan mode carries in part. Taking the done mark off, running the architect and refusing changes to done tasks can be reused. Its plan check cannot be used as it is: it refuses added tasks and any change to `covers`, `title` or the plan's criteria hash. An amendment needs its own kind of re-plan with the wider limits of AC-278.5, and it must not count toward the limits of the build's or the land's re-plans.
- The plan stores only a hash of the criteria, so the earlier text has to come from the history of the spec: the version whose hash is the plan's.
- `/component:plan` asks before it re-plans a partly built spec; that question must not appear for a kept plan.
- After an amendment today, the step `red-tests` (and `land`) stays done and only plan, tasks and verification reopen (#984). AC-278.6 needs the test step to reopen for the affected criteria, and AC-278.7 needs a finished ship not to hide the reopened steps.
- Specs 266 (AC-266.8 to AC-266.10) and 269 are approved and change the same re-plan and test-freeze rules; build this one after them or on top of what has landed.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-26 created
- 2026-12-26 priority P2, as set on issue #1659
- 2026-12-26 approved
