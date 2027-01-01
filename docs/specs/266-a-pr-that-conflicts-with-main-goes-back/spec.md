---
spec_id: 266-a-pr-that-conflicts-with-main-goes-back
title: A PR that conflicts with main goes back to re-plan
status: done
priority: P1
shape: platform
explored: true
---

# 266 — A PR that conflicts with main goes back to re-plan

## Problem

When a ship reaches landing and its pull request conflicts with `main` in a hand-written file, the land stops with "rebase is a human decision" and the run escalates with cause `decision` (spec 171). The person's answer resumes the unit at landing, which refuses again, so the spec can never move on without someone editing state files or merging by hand. The build already knows how to settle such a conflict: a task whose merge conflicts is re-planned by the architect and built again on top of the merged work. But that re-plan starts only inside the build, never from the land. Specs 247 (PR #1522, 22 files), 255 (PR #1568, 5 files) and 257 (PR #1565) are stuck this way today.

## Stories

As someone shipping unattended, I want a pull request that conflicts with `main` to go back to the build, re-plan only the conflicting tasks on top of current `main`, rebuild them and land again, so that a busy `main` does not stop my spec.

As the person who answers stops, I want to send a unit that is already stopped at landing for a conflict back to the build by answering its stop, so that I never edit state files.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat` and the plugins).

## Acceptance criteria

Going back to the build.

- **AC-266.1** Given a ship whose land finds that its pull request conflicts with `main` in at least one path that the land's own resolutions (generated files, ADR index, rule registers) do not settle, when the land runs, then it merges nothing, aborts the merge attempt so the feature branch holds no half-merged state, does not escalate, moves the ship back to the build phase with the conflicting paths recorded, and prints one line `back to build: <PR> conflicts with main in <paths>; re-plan of the tasks that touch them`. This supersedes the stop clause of AC-171.6 and of AC-184.7 for a ship's land only (see Notes for the architect).
- **AC-266.2** Given a ship back in the build after a land conflict, when the re-plan runs, then the tasks whose files include a conflicting path are reopened, every other done task stays done with its commits unchanged, the architect runs in re-plan mode without asking the person, and the re-plan is accepted only if it changes nothing but `files`, `depends_on` and `parallel_safe` of tasks that are not done; any other change is refused as a BLOCKER.
- **AC-266.3** Given an accepted re-plan after a land conflict, when the ship goes on, then the reopened tasks are built from the feature branch with current `main` merged into it, the whole verification runs again, the same pull request is updated by a push without force, and the land runs again and merges when its checks are green. After it, `main` is an ancestor of the merged head, no committed file contains conflict markers (`<<<<<<<`, `=======`, `>>>>>>>` line starts), and the PR's "How this was built" block names the land re-plan with its conflicting paths and reopened tasks.

Bounds.

- **AC-266.4** Given a re-plan after a land conflict, when the architect reports a BLOCKER or the re-plan is refused twice, then the re-plan is aborted, the feature branch is left as it was before the re-plan, and the ship escalates with cause `decision` and a reason that names the conflicting paths.
- **AC-266.5** Given a ship that already had one re-plan after a land conflict, when its land finds that the same pull request conflicts with `main` again, then it does not re-plan a second time: the merge attempt is aborted and the ship escalates with cause `decision`, naming the conflicting paths and that one land re-plan was already made.

A unit already stopped.

- **AC-266.6** Given a dispatcher unit that ended escalated at landing because its pull request conflicts with `main` (including stops recorded before this spec, such as those of specs 247, 255 and 257), when the person answers its stop with `cplat dispatch answer`, then the answer is recorded as today, the unit goes on from the build with the re-plan of AC-266.2 instead of from the land, its count of land re-plans starts at 0, the output says `answered: spec <n>; it goes on from build (re-plan after a land conflict)`, and no state file is edited by hand.

Files that no task lists (#1662).

- **AC-266.8** Given a land conflict in `spec.md` or `plan.md` of the spec being shipped, when the land or the re-plan runs, then code settles it without a re-plan of any task: the approved text (criteria, non-goals, assumptions) is main's, the status and the `done` marks are this run's, and the Changelog lines of both sides are kept once each. When both sides changed the approved text itself, the run stops with cause `decision` and names the criteria that differ.
- ~~**AC-266.9**~~ superseded by AC-298.9 on 2026-12-31: Given a land conflict in the gate samples manifest (`tests/cplat/fixtures/gates/manifest.yml`), when the re-plan runs, then main's version is taken, no task is reopened for it, and the samples are restamped with a recorded reason after the reopened tasks are built. When the restamp is refused because a real capture is needed, the run stops as today and says so.
- **AC-266.10** Given a land conflict in any other path that no task lists and that the branch history assigns to no task, when the re-plan runs, then the architect gets the path with the branch's change to it and adds it to the `files` of exactly one existing task, which is reopened if it was done; the check of AC-266.2 accepts this one addition; the run goes on without asking the person. Only when the architect reports a BLOCKER for the path does the run stop as in AC-266.4, naming the path.

What stays.

- **AC-266.7** Given a land whose conflict with `main` is settled by the land's own resolutions (generated files of AC-171.6, the ADR index of AC-184.6, rule registers of AC-184.7), when it lands, then it settles it and merges as before, with no re-plan; given `cplat pr wait --merge` outside a ship, a conflict in any other file still stops with "rebase is a human decision"; given a dispatcher unit that stopped for any other reason, its answer still resumes it from the phase in its ship state. (guard)

## Non-goals

- Resolving conflict markers automatically, by a script or by an agent editing them.
- Changes to how a task-merge conflict inside the build is handled (the build's own re-plan stays as it is).
- Rebasing, or force-pushing the feature branch or `main`.
- Changes to the repo merge lock, its catch-up rounds or its fast lane.
- A re-plan for `cplat pr wait --merge` outside a ship, or for a system ship's gitops pull request.

## Assumptions

- **A1** A conflict with `main` is never resolved by hand or by an agent editing conflict markers; a re-plan rebuilds the conflicting tasks from the feature branch merged with `main` (affects AC-266.2, AC-266.3) (decided in explore).
- **A2** The rebuilt tasks start from `main`'s current version of each conflicting path, so the branch's earlier change to those paths is a reference for the coder and is never merged or cherry-picked back, as in the build's own re-plan (other option: revert the conflicting tasks' commits first, then merge `main`; affects AC-266.3).
- **A3** The whole verification runs again after the rebuild, because `main` changed under every task (other option: only the criteria of the reopened tasks; affects AC-266.3).
- **A4** The same pull request is updated in place by a push without force, keeping its number, review history and links (other option: close it and open a new one; affects AC-266.3).
- **A5** At most 1 re-plan after a land conflict per ship run; a person's answer to the stop that follows starts a new count (other option: 2 per run, or bounded only by the budget; affects AC-266.5, AC-266.6).
- **A6** The re-plan, the rebuild and the second verification count toward the unit's existing budget; no budget is added for them (other option: a separate allowance for a land re-plan; affects AC-266.3).
- **A7** Every ship run goes back to the build on such a conflict, attended or unattended, because both use the same land (other option: only dispatcher and headless runs; affects AC-266.1).
- **A8** Any answer to a stop of this kind sends the unit back to the build; the answer text is recorded but does not choose another route (other option: only an answer with a keyword such as `replan` does; affects AC-266.6).
- **A9** A conflicting path that no task lists in its `files` reopens the task whose commits last changed that path on the feature branch; with no such task, AC-266.8 to AC-266.10 decide (amended 2026-12-23 by the person, #1662; was: a BLOCKER; affects AC-266.2, AC-266.4).
- Decided by the user (2026-12-22, stop of spec-266.1): PR 1592 has red cplat test shards 2,3,4 and red ci-success; cplat component ship land never reported RED (gh network errors during wait) and tried to merge, failing with the --admin hint; shard logs need fetching and the fix on the feature branch Answer: "Yes, go ahead: fetch the logs of the red cplat test shards 2, 3 and 4 of PR 1592, fix the failures on feature/266 (never merge with --admin, never on red), push, and wait for green CI with cplat pr wait before landing."
- Decided by the user (2026-12-22, stop of spec-266.1): PR 1592 has red cplat test shards 2,3,4 and red ci-success; cplat component ship land never reported RED (gh network errors during wait) and tried to merge, failing with the --admin hint; shard logs need fetching and the fix on the feature branch Answer: "Fixed: the land_merge unit test repos had no git identity, so git merge failed on CI runners (empty ident name). Fixture now sets a repo-local identity (commit pushed). Wait for CI on #1592 and land; on a red check, report it."
- Decided by the user (2026-12-22, stop of spec-266.2): May the feature branch merge origin/main (or rebase) and resolve the conflicts, then land again? Answer: "Merged origin/main into the branch (55e33ab9). The only conflict was the generated docs/backlog.md, regenerated with cplat spec index; spec check is green. Pushed. Wait for CI on #1592 and land; on a red check, report it."

## Notes for the architect

- Supersession: AC-171.6 (spec 171, done) and AC-184.7 (spec 184) each hold a regeneration or merge rule that stays in force, followed by a stop clause ("a conflict that touches any other file ... stops ... rebase is a human decision"). Only that stop clause, and only for a ship's land, is replaced by AC-266.1. The criteria cannot be struck whole without losing their other behaviour, so this is recorded in plain words, as spec 262 did for AC-210.7, and no `(replaces …)` marker is used. A Changelog line in specs 171 and 184 naming AC-266.1 would make it visible there.
- ADR-092 (rule 4: "Any other conflict ... stays a person's decision"; Consequences: "resolving hand-written conflicts stay out of every automatic path") and ADR-089 ("A conflict is a human decision, as before") say the same. The re-plan resolves no conflict by hand and rebuilds instead, but these ADRs need an amendment or a new ADR stating that a ship's land sends a conflict back to the build.
- The build's re-plan after a task-merge conflict (`/component:build` 2.4a, the build re-plan reference) is the procedure to reuse; the land conflict's paths take the place of the pending task conflict.
- `cplat dispatch answer` resumes from the `phase` of the stopped run's ship state; a land-conflict stop needs to resume from the build.

## Open questions

None.

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 approved
- 2026-12-22 building
- 2026-12-22 done
- 2026-12-22 answer to the stop of spec-266.1 approved by the user: "Yes, go ahead: fetch the logs of the red cplat test shards 2, 3 and 4 of PR 1592, fix the failures on feature/266 (never merge with --admin, never on red), push, and wait for green CI with cplat pr wait before landing."
- 2026-12-22 answer to the stop of spec-266.1 approved by the user: "Fixed: the land_merge unit test repos had no git identity, so git merge failed on CI runners (empty ident name). Fixture now sets a repo-local identity (commit pushed). Wait for CI on #1592 and land; on a red check, report it."
- 2026-12-22 answer to the stop of spec-266.2 approved by the user: "Merged origin/main into the branch (55e33ab9). The only conflict was the generated docs/backlog.md, regenerated with cplat spec index; spec check is green. Pushed. Wait for CI on #1592 and land; on a red check, report it."
- 2026-12-23 draft: amend: a land re-plan settles or assigns files that no task lists (#1662)
- 2026-12-23 amended: files that no task lists are settled in code or assigned by the architect (new AC-266.8 to AC-266.10, AC-266.2 and A9 changed; #1662), by the person's decision
- 2026-12-23 approved; the old plan is plan.v1.md
- 2026-12-27 building
- 2026-12-29 amended: AC-266.2 has its built wording again, and the one addition its check accepts is stated in AC-266.10 only, so the tests of the built criterion stay as they are, by the person's decision
- 2026-12-29 approved
- 2026-12-30 done
- 2026-12-30 correction C1 approved by the user: tests/cplat/test_266_land_back_to_build.py (sha256 0ade0c8d1a74e2402da8b6a0fd8c03b5d65db7eda266ac284ffaf7d4aab8afcb)
- 2026-12-31 AC-295.1 supersedes the stop of the dispatcher's land of a ship unit: it now goes back to the build like `ship land` (spec 295)
- 2026-12-31 AC-266.9 superseded by AC-298.9 (spec 298: when the restamp is refused, the run captures the samples itself)
- 2026-12-31 approved: AC-266.9 is superseded by spec 298; the person approved this with spec 298 (assumption A8)
