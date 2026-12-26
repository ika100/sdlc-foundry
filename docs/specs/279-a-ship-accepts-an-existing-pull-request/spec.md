---
spec_id: 279-a-ship-accepts-an-existing-pull-request
title: A ship accepts an existing pull request for a gitops task
status: done
priority: P1
shape: platform
tracks: [1700, 1680]
---

# 279 — A ship accepts an existing pull request for a gitops task

## Problem

A component plan can hold a gitops task: a change in the system repo that the component ship opens and merges itself (spec 076). Sometimes that change is already in a pull request of the system repo, opened by the system ship or by a person. The component ship cannot use it.

One system ship stopped on this twice, on 24 and 25 December 2026. First, `cplat component ship gitops prepare` offered only a new branch from `main`, so the session did not know where to commit, and git in that checkout needed a permission an unattended run cannot give (#1680). Then `cplat component ship pr` refused with `gitops task(s) without a PR: g1`, although the task was done in the existing PR (#1700). No command records such a PR, so each stop needed a person.

## Stories

- As someone shipping a system spec unattended, I want a component ship to use the system repo PR that already holds its gitops change, so that the run neither stops nor makes the change twice.
- As the author of that PR, I want the ship to merge it in the planned order and otherwise leave it alone, so that my work is not closed or overwritten.

## Acceptance criteria

In these criteria, a PR **covers** a gitops task when all of this holds: it is in the task's `repo:`, it targets that repo's default branch, it is open or merged, and it changes every path in the task's `files:`.

- **AC-279.1** Given a ship run with gitops task `g1` and a PR that covers it, when `cplat component ship gitops use g1 <PR URL>` runs, then it exits 0, records the PR for `g1` and prints the task, the PR and its state (`open` or `merged`), and `cplat component ship pr` no longer reports `g1` as a task without a PR.
- **AC-279.2** Given a PR that does not cover `g1`, when `gitops use` runs, then it exits 1, records nothing and names the reason: the other repo, the other target branch, closed without merging, or each path of `files:` the PR does not change. It also exits 1 when the ship already opened its own PR for `g1`, naming that PR.
- **AC-279.3** Given a recorded PR the ship did not open, when the ship reaches the task's `order:`, then an open PR is waited for and merged in plan order as the ship's own PR is, a draft that the system ship opened is marked ready first, a draft that a person opened stops the ship with one line that names the PR and asks its author to mark it ready, a red check stops the ship with the same report, and an already merged PR counts as done. The ship never closes that PR, pushes to its branch, deletes its branch or edits its title or body.
- **AC-279.4** Given a component ship started by a system ship, when `cplat component ship gitops prepare g1` runs and a PR the system ship passed on covers `g1`, then that PR is recorded as in AC-279.1, no branch is created, and the output says that `g1` is covered by it and nothing is to be committed. The system ship passes on its own gitops entry PR without being told, and any PR given with `--gitops-pr <PR URL>` (repeatable) to `cplat system ship repo start` or `repo resume`, also when it restarts the repo's session.
- **AC-279.5** Given a joint run (spec 144) in which the recorded PR is the system ship's one dev PR, when the component ship lands and deploys, then it neither waits for that PR nor merges it, prints that the PR lands with the system ship, and merges its own component PR. The dev PR is merged once, by `cplat system ship land`.
- **AC-279.6** Given an unattended ship with a gitops task that no PR covers, when the session edits files in the checkout that `gitops prepare` printed and runs `cplat component ship gitops pr <task> --title <title> --body-file <file>`, then no edit is refused for a missing permission, and the command itself runs `devbox run validate` there, commits the changes signed off with the title as message, pushes and opens the draft PR. A red validation exits 1 with the end of its output, and nothing is committed or pushed.
- **AC-279.7** Given a gitops task without a recorded PR and without a passed-on PR that covers it, when `gitops prepare`, `gitops pr` with changes already committed, or `cplat component ship pr` runs, then each behaves as before: a checkout on `spec/<spec_id>-<task>`, a draft PR, and the refusal that names the task without a PR. (guard)

## Non-goals

- Searching the system repo for a PR that might cover a task. A PR is used only when it is recorded or passed on.
- Judging whether the PR's content is right. The check compares paths; the PR's own checks and review judge the content.
- Adding commits to an existing PR that covers a task only in part.
- Resolving a conflict in the existing PR. It stops the ship as a conflict in its own gitops PR does.
- Git commands in the gitops checkout for unattended sessions in general.

## Assumptions

- **A1** The PR must change every path in the task's `files:`; a listed folder counts when the PR changes a file below it (other option: record it with a warning when paths are missing; affects AC-279.1, AC-279.2).
- **A2** A merged PR is accepted for an `after-release` task too, although it landed earlier than planned (other option: refuse it; affects AC-279.1, AC-279.3).
- **A3** Recording a PR is the consent to merge it, also when a person opened it, but not to mark a person's draft ready, because a draft says that its author is not finished (decided by the user 2026-12-26; affects AC-279.3).
- **A4** The ship keeps the branch of a PR it did not open (other option: delete it after the merge, as for its own PR; affects AC-279.3).
- **A5** The ship does not add the `Service-ref` line of spec 098 to a PR it did not open, so gitops CI checks that PR against the released definitions unless its author added the line (other option: add the line when none is there; affects AC-279.3).
- **A6** In a joint run the dev PR is left to the system ship, because spec 144 lands dev once for the whole spec (other option: the component ship merges it in task order, which would land dev early; affects AC-279.5).
- **A7** When a passed-on PR does not cover a task, the ship goes on with its own branch and prints one line with the reason (other option: stop and escalate; affects AC-279.4, AC-279.7).
- **A8** `cplat` commits in the gitops checkout, so the session gets no new git permission; it may only edit files in the checkout the run itself made (decided by the user 2026-12-26; other option: allow git commands for that checkout; affects AC-279.6).
- **A9** One PR may cover several gitops tasks and is merged once, at the first of them (other option: one PR per task; affects AC-279.1, AC-279.3).
- Decided by the user (2026-12-26, stop of spec-279.1): no progress: ci: 2 equivalent failures in a row without fewer failing checks; last: e2e backups (render → build → k3d → Gateway)|unknown|Downloaded pydantic-core Downloaded pygments Prepared 20 packages in Installed 21 packages in + annotated-types==0.8.0 + colorama==0.4.6 + copier== Answer: "The red e2e backups job was the runner's network: GitHub answered 503 while k3d was downloaded, twice. The rerun is green on the same commit. The change is fine: land the open pull request #1726, bringing it up to date with main first if needed."
- Decided by the user (2026-12-26, stop of spec-279.2): PR #1726 is red only on e2e cluster: the k3d download returned HTTP 503 (environment, not spec 279 code). The rerun was refused while the e2e workflow was running, and the network to api.github.com is now down. When the network is back: gh run rerun 51988159664 -R ika100/sdlc-foundry --failed, then cplat component ship land.
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at c6acdbd0, 1 commits behind origin/main: fixes merged since are not in this run. Answer: "The k3d download failed with HTTP 503 on the runner; the change is fine. The failed job of run 51988159664 is running again. Wait for it, then land the open pull request #1726, bringing it up to date with main first."

## Notes for the architect

- The gitops checkout lies inside the component clone's git folder, where unattended sessions are restricted. The system ship already avoids this for its entry by letting `cplat` apply, validate and commit.
- The PR's file list must be read completely; GitHub returns it in pages.
- A remote build slot escalates every ship with gitops state as one that "opened gitops pull requests". Check that this wording and rule still fit a PR the ship did not open.
- The instructions a ship session reads for gitops tasks must name the covered case.

## Open questions

- ~~May a ship mark a pull request ready and merge it when a person opened it, because that pull request was recorded or passed on (A3)?~~ Decided by the user (2026-12-26): yes for an open pull request, never a person's draft.
- ~~May an unattended session edit files in the system repo checkout that the run itself made (A8)?~~ Decided by the user (2026-12-26): yes, only in the checkout the run itself made.

## Changelog

- 2026-12-26 created
- 2026-12-26 priority P1 proposed at the triage
- 2026-12-26 approved
- 2026-12-26 building
- 2026-12-26 done
- 2026-12-26 answer to the stop of spec-279.1 approved by the user: "The red e2e backups job was the runner's network: GitHub answered 503 while k3d was downloaded, twice. The rerun is green on the same commit. The change is fine: land the open pull request #1726, bringing it up to date with main first if needed."
- 2026-12-26 answer to the stop of spec-279.2 approved by the user: "The k3d download failed with HTTP 503 on the runner; the change is fine. The failed job of run 51988159664 is running again. Wait for it, then land the open pull request #1726, bringing it up to date with main first."
