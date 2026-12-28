---
spec_id: 254-approve-and-ship-overlaps-the-spec
title: Approve and ship overlaps the spec landing
status: done
priority: P1
shape: platform
---

# 254 — Approve and ship overlaps the spec landing

## Problem

A spec step in a component repo ends in three serial waits after the person says "approve":

1. **The land.** `/component:spec approve` (A) runs `cplat spec approve`, commits, and `cplat spec land`, which publishes, approves the PR, marks it ready and then blocks on `pr.wait(..., mode=land_merge.CATCH_UP)` (`scripts/cplat/spec_pr.py`, `land`) until the docs-only CI of the spec PR is green and the squash merge is done. Recent journeys measured 101–139 s for that wait; in journey 46 the spec PR's CI itself took 49 s, the rest was polling, catch-up and merge.
2. **The second question.** Only then does the hand-over run `cplat next`, whose ship question (`nextquestions._ship`, "… is approved. Plan, build and land it now?") costs one more round with the person: 0.45–0.85 min in recent journeys.
3. **A cancelled CI run.** A new spec is committed and published as a draft (B, step 5) before the approval question at F. The approval commit is a second push to the same PR, so the PR's `concurrency` group cancels the first run and starts again (journey 46: run cancelled 01:07:54, rerun 01:08:43). The first run's minutes are wasted and the land waits for the rerun.

Nothing in the plan unit needs the spec on `main`: the architect reads `docs/specs/<id>/spec.md` from the checkout, and the plan's commits are local until the build opens its PR. So the plan can run while the spec PR lands, and the person can say "approve" and "ship" in one answer. Expected saving: 2–3 minutes per spec step (the land wait plus one question round), more when the land needs a catch-up.

## Stories

As someone approving a spec, I want one answer that approves it and starts the ship, so that I am not asked "Ship it?" two minutes later.

As that person, I want the plan to start while the spec PR is still in CI, so that the docs-only CI is not on my critical path.

As the coordinator, I want the ship to stop with a clear reason when the spec PR does not land, so that nothing is built on a spec that never reached `main`.

## Acceptance criteria

- **AC-254.1** Given a spec with no open questions, when the approval question at F is asked, then its options are "Approve and ship (Recommended)", "Approve only", "Change an assumption" and "I'll review the file first".
- **AC-254.13** Given the option "Approve only" is chosen, when the spec is approved, then today's path runs unchanged (approve, land in the foreground, hand-over). (guard)
- **AC-254.2** Given "Approve and ship", when the coordinator acts, then `cplat spec approve <id>` and the approval commit run, then `cplat spec land <id> --detach` publishes (commit, push, review or comment, ready) in the foreground and starts the CI wait and merge as one detached process (the `detached` module, own log file, pid and log recorded in the spec's land state), and returns within 15 s of the push with a line naming the PR, the pid and the log.
- **AC-254.3** Given a detached land was started, when the coordinator continues, then it starts `/component:ship <id>` at once, without a `cplat next` round, and the ship's plan unit runs while the spec PR is in CI.
- **AC-254.4** Given a detached land, when it merges the spec PR, then it deletes the remote branch as today but runs none of `land_merge`'s local cleanup steps (no switch, no pull, no local branch deletion), so that it never touches the working tree or the local `feature/<id>` the ship works on.
- **AC-254.5** Given a ship whose spec PR is landing in the background, when the ship reaches its first push of `feature/<id>` (the build's PR, or any earlier push), then it first waits for the detached land (the join), and pushes nothing to `feature/<id>` before the join, so that no plan or build commit ever enters the spec PR.
- **AC-254.6** Given the join finds the spec PR merged, when the ship continues, then it fetches `origin/main`, merges it into the local `feature/<id>` (never a rebase, never a forced push), confirms that `docs/specs/<id>/spec.md` reads the same on `origin/main` and on the branch, and pushes; `main` moving under the branch during the plan (other merges, the land's catch-up merge on the remote branch) needs no step by hand.
- **AC-254.14** Given the land regenerates the spec PR after the branch took the base in, when it runs, then it keeps its behaviour of today and its branch stays. (guard)
- **AC-254.7** Given the join finds the spec PR not merged (red check, a conflict the catch-up could not settle, closed PR, or a land process that died), when the ship reaches the join, then it stops with `STOPPED: spec PR <url> did not land: <the land's last result line>`, keeps the local plan commits, pushes nothing, and `cplat next` shows one stopped item whose choice runs `cplat spec land <id>` in the foreground and then resumes the ship.
- **AC-254.8** Given the spec is changed while its land runs in the background (an amend, or `cplat spec set-status` away from approved), when the change is made, then the detached land is stopped before the PR merges and the ship stops at its next step with the reason `spec <id> changed while landing: approve it again`.
- **AC-254.9** Given a new spec with no open questions, when B reaches its last step, then the coordinator asks the approval question at F before `cplat spec publish`: "Approve and ship" or "Approve only" lead to a single push (the land's), "Change an assumption" or "I'll review the file first" publish the draft as today. In a recorded journey, the spec PR of an approved-at-once spec has no cancelled CI run caused by its own approval push.
- **AC-254.10** Given a spec with open questions, when they are answered, then the draft is published as today (the person may want to read it on GitHub) and F offers the same options as AC-254.1.
- **AC-254.11** Given a recorded journey with an "Approve and ship" answer, when its spec step is measured from the approval answer to the first plan-unit call, then it takes at most 20 s (journey 46: the land wait plus the ship question round, 2–3 min), and no ship question is asked for that spec.
- **AC-254.12** Given `CPLAT_SPEC_LAND_OVERLAP=0` in the environment, when "Approve and ship" is chosen, then the land runs in the foreground and the ship starts after it, without the second question (the fallback when the overlap misbehaves).

## Non-goals

- System specs (`/system:spec approve` and `/system:plan`): the system plan is committed in the gitops-app repo and its PR is a different flow; a later spec can adopt the same detached land.
- The dispatcher's unattended spec path, which approves nothing.
- Merging the spec PR without its checks, GitHub auto-merge or merge queues (GitHub Free).
- Changing what the spec PR holds (only `docs/specs/<id>/`).

## Assumptions

- **A1** The join sits before the ship's first push of `feature/<id>`, not at the end of the plan unit: the plan and the build's local work both overlap the land (other option: join at the end of the plan unit, simpler to reason about, saves less when the plan is short; affects AC-254.5).
- **A2** The ship keeps the branch name `feature/<id>` and reuses it after the spec PR merged and the land deleted the remote branch; if the remote branch still exists at the join, the ship waits up to 60 s for the land's cleanup, then stops (other option: the build uses a new branch `feature/<id>-build`; affects AC-254.5, AC-254.6).
- **A3** The approval stays the person's own word: "Approve and ship" is one answer that carries both, and is offered only when no question is open (other option: keep two questions and only overlap the land; affects AC-254.1, AC-254.3).
- **A4** The fallback is the environment variable of AC-254.12 plus the "Approve only" option; no setting in `.platform-settings.yml` (other option: a per-repo setting; affects AC-254.12).
- Decided by the user (2026-12-16, stop of spec-254.1): Remove "(guard)" from AC-254.8 (all its behaviour is new: spec_land_bg/join stop) and keep only the already-true part of AC-254.10 as guard, or leave the marks and tag each new-behaviour test with an unmarked criterion as well? Answer: "Decided by the user on 2026-12-16: drop the (guard) marks on AC-254.8 and AC-254.10 in the spec (amend it in this PR); both describe new behaviour, so their tests are expected to fail at red time. Continue the red-tests unit and the build."
- Decided by the user (2026-12-17, stop of spec-254.2): Accept these 21 module-missing errors and 2 partial-guard passes as legitimately red and finish the unit with cplat component build reviewed? Answer: "Decided by the user on 2026-12-17: split AC-254.1 and AC-254.6 each into one plain criterion and one separate criterion that ends in a plain (guard), with the same meaning; no partial '(guard for ...)' marks. The setup-phase 'does not exist yet' test errors are a platform red-check classification bug that will be fixed separately; once that fix is on main, re-run the red check."
- Decided by the user (2026-12-18, stop of spec-254.3): Re-approve spec 254 after the AC-254.1/.6 split so the ship can set it done and open the PR? Answer: "Approved by the user on 2026-12-18 (cplat spec approve 254 has run in your worktree; spec.md is approved, plan.md moved to plan.v1.md, uncommitted). Commit that, re-plan only for the split criteria (keep the built tasks; the code and verification already pass), run verification again and set the spec done."
- Decided by the user (2026-12-18, stop of spec-254.4): Run cplat spec approve 254 in this worktree now, then re-plan only the AC-254.1/.6 split and re-verify? Answer: "Approved by the user on 2026-12-18 (spec approved in your worktree). Commit it, re-plan only for the split criteria (keep the built tasks; code and verification already pass), verify again and set the spec done."
- Decided by the user (2026-12-18, stop of spec-254.5): Rebase feature/254-approve-and-ship-overlaps-the-spec onto main and resolve the two conflicts Answer: "Rebased by the user's session on 2026-12-18 (the user approved the rebase): the branch is on origin/main (head 7f000444, 0 behind, all commits signed off) and force-pushed; land_merge.py keeps main's settle() structure with spec 254's local-mode checks, plugins/component/commands/spec.md takes spec 254's B step 5 and keeps #1508's rules, component plugin at 1.34.0, prompts trimmed to 423691 of 423695 bytes. Continue from where the unit stopped."
- Decided by the user (2026-12-19, stop of spec-254.6): Rebase feature/254-approve-and-ship-overlaps-the-spec onto origin/main, resolve spec.md and land_merge.py, rerun cplat platform rules check, then land again? Answer: "Checked by the user's session on 2026-12-19: there is no real conflict. The branch (rebased onto origin/main on 2026-12-18) merges cleanly with origin/main (git merge --no-ff --no-commit origin/main: no conflicted file, checked at main 49f09d1e and earlier). Push the unpushed answer commit, then run cplat component ship land again. If land reports a conflict again, put its full output and git status in the escalation instead of a rebase question."

## Risks and fallback

- **Two writers on one checkout.** Today's land cleanup switches to `main` and deletes the local branch; run concurrently it would pull the ship's branch away. AC-254.4 removes the local steps from the detached land; the join (AC-254.6) does the local update instead.
- **The spec PR fails after the plan started.** The plan work is kept, nothing is pushed, and the person gets one stopped item (AC-254.7). The plan of a spec that later needs an amend may be wasted; the cost is one architect run, rare because docs-only CI fails rarely.
- **`main` moves during the overlap.** The land's catch-up may add a merge commit to the remote `feature/<id>`; the local branch diverges from it, which is harmless because the ship never pushes before the join and the remote branch is deleted at the merge.
- **The spec changes while landing.** AC-254.8 stops the land so that an amended, unapproved spec never merges under a running ship.
- **Fallback.** "Approve only" and `CPLAT_SPEC_LAND_OVERLAP=0` give back today's serial order; AC-254.7's stopped item recovers a failed land without editing state.

## Open questions

None. Decided by the user on 2026-12-14, as suggested: Q1 "Approve and ship" is the recommended (first) option; Q2 the ship joins the spec PR before its first push; Q3 the change covers the platform repo's own spec PRs too.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-14 created
- 2026-12-14 priority P1 proposed: P1: normal bug or feature
- 2026-12-14 approved
- 2026-12-15 building
- 2026-12-16 answer to the stop of spec-254.1 approved by the user: "Decided by the user on 2026-12-16: drop the (guard) marks on AC-254.8 and AC-254.10 in the spec (amend it in this PR); both describe new behaviour, so their tests are expected to fail at red time. Continue the red-tests unit and the build."
- 2026-12-17 draft: the answer changes criteria
- 2026-12-17 answer of the user changes criteria: "Decided by the user on 2026-12-17: split AC-254.1 and AC-254.6 each into one plain criterion and one separate criterion that ends in a plain (guard), with the same meaning; no partial '(guard for ...)' marks. The setup-phase 'does not exist yet' test errors are a platform red-check classification bug that will be fixed separately; once that fix is on main, re-run the red check."; back to approval
- 2026-12-18 approved; the old plan is plan.v1.md
- 2026-12-18 draft: the answer changes criteria
- 2026-12-18 answer of the user changes criteria: "Approved by the user on 2026-12-18 (cplat spec approve 254 has run in your worktree; spec.md is approved, plan.md moved to plan.v1.md, uncommitted). Commit that, re-plan only for the split criteria (keep the built tasks; the code and verification already pass), run verification again and set the spec done."; back to approval
- 2026-12-18 approved
- 2026-12-18 answer to the stop of spec-254.4 approved by the user: "Approved by the user on 2026-12-18 (spec approved in your worktree). Commit it, re-plan only for the split criteria (keep the built tasks; code and verification already pass), verify again and set the spec done."
- 2026-12-18 building
- 2026-12-18 done
- 2026-12-18 answer to the stop of spec-254.5 approved by the user: "Rebased by the user's session on 2026-12-18 (the user approved the rebase): the branch is on origin/main (head 7f000444, 0 behind, all commits signed off) and force-pushed; land_merge.py keeps main's settle() structure with spec 254's local-mode checks, plugins/component/commands/spec.md takes spec 254's B step 5 and keeps #1508's rules, component plugin at 1.34.0, prompts trimmed to 423691 of 423695 bytes. Continue from where the unit stopped."
- 2026-12-19 answer to the stop of spec-254.6 approved by the user: "Checked by the user's session on 2026-12-19: there is no real conflict. The branch (rebased onto origin/main on 2026-12-18) merges cleanly with origin/main (git merge --no-ff --no-commit origin/main: no conflicted file, checked at main 49f09d1e and earlier). Push the unpushed answer commit, then run cplat component ship land again. If land reports a conflict again, put its full output and git status in the escalation instead of a rebase question."
