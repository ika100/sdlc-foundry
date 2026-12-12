---
spec_id: 252-the-release-does-not-wait-for-its-follow
title: The release does not wait for its follow-up PRs
status: done
priority: P1
shape: platform
---

# 252 — The release does not wait for its follow-up PRs

## Problem

`cplat system release` (spec 237) starts one detached driver that releases every component in parallel: target, gates, wait for the commit's CI, tag, wait for the tag's CI, the follow-up, then closing the linked issues (`sysrelease_driver.Release.release`). The follow-up (`sysrelease_followup.write`) opens one PR per component with the CHANGELOG entry and the next development version, and then runs `cplat pr wait <url> --merge` inside the driver. `cplat system release wait` returns `DONE:` only after every driver step ended, so the coordinator and the person wait in the foreground for each follow-up PR's CI and merge. Nothing later in the journey needs those PRs: the tag and its image are what staging and prod use.

Journey 41 (platform 5.39.0), sentence 9: `system release wait` took 3.9 min, of which **2.3 min (09:32:25 to 09:34:42) were the follow-up PRs**, whose CI runs took 1.5–1.9 min each, plus the merges. #1384 (5.39.0) made the result table say `#6 merged` in the Follow-up PR column, which is only true because the release waited for it. Merging without the wait changes what that cell, and `DONE:`, mean.

GitHub's auto-merge can't carry this: the platform's repos run on the GitHub Free plan, where private repositories have no auto-merge and no branch protection, so a merge on green CI is done in code (`cplat pr wait --merge`).

## Stories

As someone releasing a system, I want the release to end once the tags and images are done and the issues are closed, so that I go on to prod while the bookkeeping PRs merge on their own.

As that person, I want to be told when a follow-up PR did not merge, so that a red CHANGELOG PR is not forgotten.

## Acceptance criteria

The criteria describe option A, the recommended answer to the open question.

- **AC-252.1** Given a component's follow-up PR is opened, when the driver continues, then it starts one detached `cplat pr wait <url> --merge -R <repo>` for that PR (through the `detached` module, with its own log file), records the PR, the waiter's pid and its log in the component's result, and goes on to the `issues` step without waiting for the PR's checks.
- **AC-252.2** Given every component reached its follow-up and issues steps, when `cplat system release wait` reports, then it ends `DONE:` without waiting for the follow-up PRs, and the head line says how many follow-up PRs are still merging (`DONE: system taskboard released 2 component(s), skipped 0; 2 follow-up PR(s) merge in the background`). In a recorded journey without network retries, `release wait` ends within 30 s of the last `wait-tag` step (journey 41: 2.3 min).
- **AC-252.3** Given the result table, when it is printed, then the Follow-up PR cell reads `#6 merged` only when GitHub reports the PR merged at that moment, `#6 merging (log <path>)` while its waiter runs, and `#6 not merged: <the waiter's last result line> <url>` when the waiter ended without a merge. A merged state is never shown from the driver's record alone (keeps #1384's honest cell).
- **AC-252.4** Given a follow-up waiter ended without a merge (a red check, a conflict it could not settle, or a waiter that died), when `cplat next` runs in the gitops-app repo or in that component's repo, then it shows one stopped item `release follow-up <url> not merged: <reason>` whose choice runs `cplat pr wait <url> --merge -R <repo>` again; a merged follow-up shows nothing.
- **AC-252.5** Given a component whose previous follow-up PR is still open, when `cplat system release` starts a new release, then that component is skipped with the reason `follow-up PR <url> of <version> is not merged yet`, so two CHANGELOG PRs never race.
- **AC-252.6** Given a follow-up PR that could not be opened (push or `gh pr create` failed), when the driver ends, then the component is stopped at `follow-up` as today, and `release wait` ends `STOPPED:` naming it. (guard)
- **AC-252.7** Given `/system:release`, when `release wait` ends `DONE:` with follow-up PRs still merging, then the coordinator prints the result and hands over with `cplat next` without waiting for them.

## Non-goals

- GitHub auto-merge, branch protection or merge queues.
- `/component:release` in a single repo, whose release agent writes and merges its own follow-up; it can adopt the same waiter in a later spec.
- Changing what the follow-up PR contains, or merging it without its checks.

## Assumptions

- **A1** The `issues` step runs right after the follow-up PR is opened, before it merges: closing an issue depends on the tag, not on the CHANGELOG (other option: close issues from the waiter after the merge; affects AC-252.1 and AC-252.2).
- **A2** The 30 s bound in AC-252.2 is measured from the run record in one journey without network retries (other option: no bound, only "no follow-up wait in `release wait`"; affects AC-252.2).
- **A3** The follow-up merges into `main` later, so the pin-dev PR of that merge's build lands in the gitops repo during the next sentence; a gitops PR opened then may need one "behind main" update, which `cplat pr wait` already does (other option: the waiter holds the merge while a gitops PR of the system is open; affects AC-252.1).

## Open questions

None. Decided by the user on 2026-12-12: A, a detached `cplat pr wait --merge` per follow-up PR; the driver ends as before. B and C are not built.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-12 created
- 2026-12-12 priority P1 given by you
- 2026-12-12 approved
- 2026-12-12 building
- 2026-12-12 done
