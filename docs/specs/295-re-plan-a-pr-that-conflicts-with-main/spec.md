---
spec_id: 295-re-plan-a-pr-that-conflicts-with-main
title: Re-plan a PR that conflicts with main automatically
status: done
priority: P1
shape: platform
tracks: [1811]
docs: needed
---

# 295 — Re-plan a PR that conflicts with main automatically

## Problem

Spec 266 sends a pull request that conflicts with `main` back to the build, but only when `cplat component ship land` finds the conflict in a session. In the weekly retro of 2026-W52 (#1811), conflicts with `main` still stopped unattended delivery 10 times. Each time a person had to rebase or start the re-plan. Three paths still end at a person. First, the dispatcher's own land of a ship unit records a conflict as `merge-failed` and escalates. Second, when GitHub refuses to bring a branch that fell behind inside the merge lock up to date, the land stops with "rebase is a human decision" and names no paths. Third, `replan-land` refuses to start on a checkout that is on another branch, has diverged from its remote branch, or has uncommitted changes, and the dispatcher escalates "the land re-plan could not start". Some stops in the retro were conflicts in files that no task lists. The amendment of spec 266 settles those in a session (AC-266.8 to AC-266.10), but an unattended run must reach that settlement without a person too.

## Stories

As someone shipping unattended, I want every conflict with `main` that a ship's land meets, whether the land runs in a session or in the dispatcher, to go back to the build for a re-plan without a person, so that a busy `main` does not stop my spec.

As the person who answers stops, I want a re-plan that cannot start to name exactly what blocked it and to go on from the build when I answer, so that I never edit state files or rebase by hand.

**Repos:** sdlc-foundry (the platform; the behaviour reaches every component repo through `cplat` and the plugins).

## Acceptance criteria

The dispatcher's land.

- **AC-295.1** Given a dispatcher ship unit in a local slot whose pull request the dispatcher lands, when that land finds a conflict with `main` in at least one path that the land's own resolutions do not settle, then the unit is not escalated and not marked `merge-failed`. Its ship state records the land re-plan as AC-266.1 does (phase `build`, the conflicting paths). Its summary reads `back to build: <PR> conflicts with main in <paths>; re-plan of the tasks that touch them`. The dispatcher then starts the unit again from the build, where the re-plan of AC-266.2 runs without asking the person.

A branch that fell behind inside the merge lock.

- **AC-295.2** Given a ship's land, in a session or by the dispatcher, whose pull request fell behind `main` while the land waited, when GitHub refuses to bring the branch up to date, then the land merges `main` into the branch locally as a trial. If the trial finds paths that the land's own resolutions do not settle, the land goes back to the build as in AC-266.1, naming those paths. If it finds none, the land settles the merge with its own resolutions, pushes without force and goes on landing. In neither case does the output say "rebase is a human decision".

Starting the re-plan.

- **AC-295.3** Given a pending land re-plan, when it starts on a checkout that has a clean tree but is on a branch other than the ship's branch, then it checks out the ship's branch and starts. When the local branch and its remote branch have diverged, it merges the remote branch into the local one without force or rebase and starts. Only when that merge conflicts does it stop with cause `decision`, naming the conflicting paths and `<branch> and origin/<branch> have diverged`.
- **AC-295.4** Given a pending land re-plan on a checkout with uncommitted changes to tracked files, when the re-plan starts, then it saves those changes as one commit on a local backup ref that is never pushed, leaves the tree clean and starts. It prints `SET ASIDE <n> changed files to <ref>` with the number of files and the ref name. The PR does not get the saved changes.
- **AC-295.5** Given a land re-plan that still cannot start for any other reason (for example a plan.md layout it cannot edit, or no ship state for the spec), when it stops, then the stop has cause `decision` and a reason that starts with `the land re-plan could not start:` and names the failed condition. When the person answers it with `cplat dispatch answer`, the unit goes on from the build with the land re-plan, its count of land re-plans restarts at 0, and the output says `answered: spec <n>; it goes on from build (re-plan after a land conflict)`.

Files that no task lists, unattended.

- **AC-295.6** Given a dispatcher or headless ship run whose land re-plan has a conflicting path that no task lists and the branch history assigns to no task (AC-266.10), when the run goes on from the build, then the architect runs in re-plan mode and adds the path to the `files` of exactly one task. The re-plan commits and the reopened task is built, all without a person. The PR's "How this was built" block names the path and the task it joined.

What stays.

- **AC-295.7** Given a conflict with `main` in `cplat pr wait --merge` outside a ship, in a one-session build (AC-292.11), in a remote slot's claim, or a second land conflict of the same ship run (AC-266.5), when the land meets it, then it still stops with cause `decision` as before, with no re-plan. (guard)

## Non-goals

- Resolving conflict markers automatically, by a script or by an agent editing them (spec 266, A1).
- More than one land re-plan per ship run; the bound of AC-266.5 stays.
- A re-plan for a remote slot's claim, for a system ship's gitops pull request, or for a one-session build.
- Rebasing or force-pushing the feature branch or `main`.
- Discarding uncommitted changes in a checkout.

## Assumptions

- **A1** The dispatcher's land goes back to the build only for ship units in a local slot. A remote slot's claim keeps today's stop, because its build ran on another machine (other option: send the claim back to its remote slot for the re-plan; affects AC-295.1, AC-295.7).
- **A2** When GitHub refuses to update a branch that fell behind, the land judges the conflict by a local trial merge, as the land already does for its own resolutions (other option: stop as today and only name the paths; affects AC-295.2).
- **A3** A diverged feature branch is joined by merging the remote branch into the local one, never by a rebase or reset (other option: reset to the remote branch, losing local commits; affects AC-295.3).
- **A4** Uncommitted changes at the re-plan's start are kept on a local backup ref, never pushed and never discarded (other option: stop for a person as today; affects AC-295.4).
- **A5** The supersession of the stop by the dispatcher's land is recorded the same way spec 266 recorded AC-171.6 and AC-184.7: in plain words and with a Changelog line in spec 266, without a `(replaces …)` marker. The reason is that AC-266.7 keeps its other clauses (other option: withdraw AC-266.7 and restate it; affects AC-295.1, AC-295.7).
- Decided by the user (2026-12-31, stop of spec-295.1): devbox run ci red only inside ci: 6 test_178_seam errors (headless ship fixture >120s) though the same tests pass alone; blocks Phase 3 of spec 295 verification Answer: "Diagnosed as the machine's load, not the branch: all 6 errors are the 120 s limit of a nested headless run while other full suites ran (load up to 195); the same file passes alone in 59 s. Change nothing and do not raise the limit. Run 'cplat quiet ci' again now that the host is quiet. If the same 6 fail again below load 12, stop and say so with the load."
- Decided by the user (2027-01-01, stop of spec-295.2): The 6 test_178_seam errors (headless ship fixture, 120 s limit) fail again at load ~5, so load is not the cause; investigate the fixture, or raise the limit? Answer: "Cause found and removed: the 6 test_178_seam errors are #1918, fixed on main by #1920. By the user's word main is merged into this branch (eb0ec7c4), with both changelog lines of spec 266 kept. Run the verification again and go on to the PR and the land."

## Notes for the architect

- Today the dispatcher's land (`land_pr`) catches `merge_lock.Conflict` (including `land_merge.Unresolvable` with paths) as `merge-failed`, and the unit is escalated with cause `decision`. AC-295.1 routes it through the same `back_to_build` as `ship land`.
- The catch-up refusal of `gh pr update-branch` raises a `Conflict` without paths, and `ship land` turns it into `CONFLICT_HINT`. AC-295.2 replaces that for a ship's land only.
- AC-295.6 may already hold if a reopened unit's session runs build 2.4a on the `land re-plan: pending` line. Check this first. If it holds, mark it `(guard)` with a spec amendment instead of building it again.
- ADR-166 says a ship's land sends a conflict back to the build. Extending that to the dispatcher's land of a ship unit fits its decision, so a Consequences bullet is enough.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-31 created
- 2026-12-31 priority P1 proposed: P1: normal bug or feature
- 2026-12-31 approved
- 2026-12-31 building
- 2026-12-31 answer to the stop of spec-295.1 approved by the user: "Diagnosed as the machine's load, not the branch: all 6 errors are the 120 s limit of a nested headless run while other full suites ran (load up to 195); the same file passes alone in 59 s. Change nothing and do not raise the limit. Run 'cplat quiet ci' again now that the host is quiet. If the same 6 fail again below load 12, stop and say so with the load."
- 2027-01-01 answer to the stop of spec-295.2 approved by the user: "Cause found and removed: the 6 test_178_seam errors are #1918, fixed on main by #1920. By the user's word main is merged into this branch (eb0ec7c4), with both changelog lines of spec 266 kept. Run the verification again and go on to the PR and the land."
- 2027-01-01 done
