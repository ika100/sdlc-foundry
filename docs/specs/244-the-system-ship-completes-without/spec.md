---
spec_id: 244-the-system-ship-completes-without
title: The system ship completes without waiting on a docs-only PR
status: done
priority: P1
shape: platform
---

# 244 — The system ship completes without waiting on a docs-only PR

## Problem

At the end of a `/system:ship` run, after `cplat system ship land` has merged the dev PR and seen dev run the change (Argo CD synced, smokes green), `cplat system ship complete` opens one more PR in the gitops repo, `docs(spec): <id> done`. It changes only `docs/specs/<id>/spec.md` (status `done`), `docs/plan/<id>.md` (repos marked done) and `docs/backlog.md`. `complete` then waits for all of that PR's checks and merges it (`appship_merge.land`). The PR starts only after land returns, so its whole CI run sits on the critical path, and it can't fail on anything the run hasn't already checked.

In journey 40 (platform 5.38.0), sentence 7, `land` took 07:14:34–07:17:54 local time: dev PR checks, Argo CD sync with addon-postgres, smokes 6/6 and 3/3. `complete`'s own PR #11 opened at 06:18:13Z and merged at 06:19:44Z, so it waited 1.5 min. `complete` and `finish` together took 2.4 min (07:17:54–07:20:18), including three 10 s network retries and a re-query of the checks of the dev PR that land had already merged. Sentence 7 took 64.8 min, and the completion PR's wait was about 2 % of it. The person sees this wait after they have already been told that dev runs the change, and every system ship run pays it.

## Stories

As a platform user running `/system:ship`, I want the run to end within seconds of dev running the change, so that I don't wait on a bookkeeping PR whose checks cannot fail on the change.

As the platform maintainer, I want the spec on `main` to read `done` only once dev ran the change, so that a red dev land never leaves a `done` spec behind.

## Acceptance criteria

The criteria below describe option A, the suggested answer to the open question. If B or C is chosen, they are rewritten before approval (see A1).

- **AC-244.1** Given a joint run (spec 144) whose dev PR `land` has just merged, when `land` starts waiting for Argo CD and the dev smokes, then the completion PR (`docs(spec): <id> done`, with the same three files as today) is already open on the new `main` and its checks are running. `land`'s output has the line `completion PR <url> opened; its checks run during the dev wait`.
- **AC-244.2** Given the dev smokes passed and the completion PR's checks are all green, when `cplat system ship complete` runs, then it merges the completion PR through the gitops slot without another check wait, and the run reaches `done`. In a recorded run without network retries, the time from `land`'s exit to `complete`'s exit is at most 20 s, where journey 40 took 1.5 min for the PR alone.
- **AC-244.3** Given the completion PR's checks are still running when the dev smokes pass, when `complete` runs, then it waits only for the remaining checks, through the same check watch as today, and then merges.
- **AC-244.4** Given Argo CD in dev went red, a dev smoke failed, or the run escalated after the completion PR opened, when `land` ends, then the completion PR is closed unmerged with a comment naming the reason and its branch is deleted. The spec's status on `main` is unchanged, and the run's report names the closed PR.
- **AC-244.5** Given `land` returned 2 (Argo CD timeout) or 3 (budget, #924) after the completion PR opened, when `land` or `complete` runs again, then the run reuses that open PR and does not open a second one. If the PR is behind `main` and conflicts, it is rebuilt from the current `main` and its checks run again.
- **AC-244.6** Given the completion PR's checks end red, when `complete` runs, then the run escalates as today, with the reason `completion PR <url> red` and the failed checks (guard)
- **AC-244.7** Given a run started with `--until repos` (spec 156), or a run without a dev PR (its gitops-app predates spec 144), when it ends, then it opens no completion PR during `land` and behaves as before this spec (guard)

## Non-goals

- Changing what the completion PR contains or what `done` means for a system spec.
- A docs-only CI for gitops-app repos in general, beyond what the chosen option needs. ADR-151 covers component templates only, and extending it to gitops-app would be a separate spec (see the open question, option B).
- The system plan PR's wait at the start of the ship (1.75 min in journey 40) and the coordinator's closing `cplat next --json`. Both are on the same critical path but are separate changes.
- Merging any PR that changes code, manifests or `system.yaml` without its checks.
- Component repos' `docs(spec): … done` PRs from `/component:ship`.

## Assumptions

- **A1** Option A is the suggested answer to the open question. The completion PR opens during `land`'s Argo CD and smoke wait, and merges only after both are green (other option: B, merge docs-only gitops PRs without waiting for checks, or C, fold the completion change into the dev PR. Either one rewrites AC-244.1 to AC-244.5).
- **A2** The completion PR opens right after the dev PR merges and `main` is pulled, before `install_operators` and the Argo CD wait, so its CI has the longest overlap (journey 40: about 1.8 min of Argo CD and smokes against about 1.5 min of CI). Other option: open it before the dev PR merges, based on the dev PR's branch. That gives more overlap but needs a rebase onto the squash-merged `main`. Affects AC-244.1.
- **A3** When the run also promotes to staging in `land` (`_staging`), the completion PR still merges once dev has passed and does not wait for staging. That is what `done` means today, because `complete` runs after `land` returns. Other option: hold the merge until staging has passed too. Affects AC-244.2.
- **A4** A closed completion PR (AC-244.4) gets no reopen. A resumed run after a fix opens a new one the next time `land` reaches the dev wait. Other option: reopen and force-push the old branch. Affects AC-244.4 and AC-244.5.
- **A5** The 20 s bound in AC-244.2 is measured from the run record's step times in one journey without network retries, the same way journey 40 was measured. Other option: no time bound, only "no second check wait". Affects AC-244.2.

## Notes for the architect

- Today's order is `appship_driver._Loop.land` → `complete_steps` → `cplat system ship complete` (`appship.complete`, which builds branch `docs/done-<id>` and calls `appship_merge.land`) → `finish` (`appship_state.finish`). To open the PR early, split `complete` into a "prepare and open" part, called from `appship_joint.land` after `dev_merged` is recorded, and a "merge" part. Record the PR URL in the run state, for example `completion_pr`, so a resume reuses it (AC-244.5).
- `appship_merge.land` already returns at once for a merged PR and goes straight to the check watch. With the PR opened earlier, its `wait_checks` usually finds every check finished.
- The completion branch is cut from the `main` that has the dev PR merged. A component PR can't merge into the gitops repo in the meantime, because every repo has passed its gate, but a person's PR can. Keep the existing `Conflict` path for that case.
- Journey 40's `complete`/`finish` also re-queried the checks of the already-merged dev PR and paid three 10 s network retries. Check where that query comes from (`needs_land`, the milestone helpers or `finish`'s run record) and drop it if nothing needs it: that is about 30 s under network trouble.
- Evidence: the API build analysis of journeys 38–40 (sentence 7 critical path, the `complete`/`finish` row) and the journey 40 record in `docs/PERFORMANCE.md`.

## Open questions

- ~~How should the system ship stop waiting on the completion PR?~~ Answered by the user on 2026-12-10: option A, as recommended (AC-244.1 to AC-244.5 are written for it). The options were:
  - ~~**A, open it during the dev wait.**~~ `land` opens the completion PR as soon as the dev PR has merged, so its CI runs during the Argo CD sync and the smokes. `complete` merges it once the smokes are green, or closes it if dev goes red. Every check still runs, and the spec on `main` reads `done` only after dev ran the change. Expected saving: about 1.5 min per run (the whole CI wait, since Argo CD and the smokes took about 1.8 min in journey 40). Cost: `complete` is split in two, and the run gains a close path for a red dev land.
  - ~~**B, don't wait for docs-only gitops PRs.**~~ When the completion PR changes only `docs/specs/**`, `docs/plan/**` and `docs/backlog.md`, `complete` merges it without waiting for its checks, and relies on docs-only CI in the style of #1375. Expected saving: the same 1.5 min, and every other docs-only gitops PR (the system spec and plan PRs) could get the same rule. Cost: gitops-app has no docs-only CI today (ADR-151 changed only the component templates). As stated, B merges with no check at all: spec-check, detect-secrets and pr-title would run only after the merge, on `main`. The safe variant B2 first brings ADR-151's docs-only path to gitops-app and still waits, which only shortens the wait to the time a docs-only run takes (about a minute, with devbox start-up).
  - ~~**C, fold the completion change into the dev PR.**~~ The dev PR also sets the spec to `done` and marks the plan, so there is no completion PR. Expected saving: the whole PR plus the check re-query, about 2 min. Cost: `main` reads `done` before Argo CD and the smokes have proved anything. A red dev land then needs a revert PR, and the refresh of the dev PR (`refresh`) has to carry the docs change.
  - ~~Recommendation: A.~~ It is the only option that keeps every check and keeps `done` meaning "dev ran it", and it saves almost all of the wait. B2 is worth its own spec later, because it would also shorten the system plan PR's wait at the start of the ship.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-10 created
- 2026-12-10 priority P1 given by you
- 2026-12-10 decided by the user: option A, the completion PR opens during the dev wait; the open question is closed
- 2026-12-10 approved
- 2026-12-11 building
- 2026-12-11 done
