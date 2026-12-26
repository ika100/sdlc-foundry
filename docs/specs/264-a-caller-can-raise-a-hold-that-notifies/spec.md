---
spec_id: 264-a-caller-can-raise-a-hold-that-notifies
title: A caller can raise a hold that notifies the owner
status: done
priority: P1
shape: platform
explored: true
---

# 264 — A caller can raise a hold that notifies the owner

## Problem

A script or another system that runs sdlc-foundry sometimes has to stop work on an item itself, for example "worker lost twice" or "issue edited after triage". Today it has no way to tell the owner. `cplat dispatch skip` holds the item, but the hold is no need: it is not in `cplat needs`, it sends no notification, and the owner learns of it only by reading `cplat dispatch status`. The dispatcher's own holds of the kind `stuck` already reach the owner through the configured channels and the daily digest. Any caller should be able to raise such a hold the same way, through one public command. The motivation is the wish to operate an instance of the platform by another system (issue #1503, milestone M0, next to specs 262 and 263); sdlc-foundry knows nothing about that system, and the command must be just as useful from a plain script on a laptop.

## Stories

- As the author of a script that runs sdlc-foundry, I want to hold an item with my own reason in one command, so that the dispatcher leaves it alone and the owner hears why.
- As the owner, I want such a hold to reach me through the channels I already configured and to show up where I see the dispatcher's own holds, so that I have one place to look.
- As the owner, I want one notification per item and reason, not one per retry of the script, so that a looping caller does not flood me.

## Acceptance criteria

Words used below. A **caller hold** is a hold raised with the new command, for example `cplat hold <item> --reason <text>`; its name and flags are the architect's choice. An **item** is a spec or an issue named as the dispatcher names them in `cplat dispatch plan` (a spec id, or an issue number such as `#42`). The **notification** is the instant notification of the new kind `hold`, routed by `notify.yaml` to the channels (github, slack, email, desktop) set for `hold`, or, where `notify.yaml` sets nothing for `hold`, to the channels set for `stuck`, with quiet hours kept as for the dispatcher's own needs.

- **AC-264.1** Given a platform repo and an item that exists there, when a caller raises a hold with a reason, then the command exits 0, and `cplat needs --json` and `cplat next --json` each list one item of the new kind `hold` for it: its object names the item and the repo, its `reason` is the caller's reason as given, and its `command` is the command that clears the hold. The text output of `cplat needs` and `cplat next` shows the item and the reason. The need stays until the hold is cleared (AC-264.5).
- **AC-264.2** Given a caller hold on an item, when a dispatcher cycle runs, then `cplat dispatch plan` and `cplat dispatch status` show the item as `held: <the caller's reason>`, and no unit starts for it while the hold stands. A unit of that item that was already running when the hold was raised is not stopped.
- **AC-264.3** Given a configured channel set for `hold` (or for `stuck` when nothing is set for `hold`) and no dispatcher running, when a caller raises a hold, then the command itself sends the notification: its title names the item and its text carries the caller's reason. Given no configured channel, the hold and the need are still recorded and the command says that nothing was sent. Given a channel that fails, the hold and the need stay recorded, the command names the failed channel and still exits 0, and the next raise of the same hold or the next notification pass of the dispatcher retries that channel.
- **AC-264.4** Given a caller hold that was notified, when the same item is held again with the same reason, by the command or seen again by the dispatcher's notification pass, then no further notification is sent and `cplat needs` still lists one item. Given the same item held with a different reason, then exactly one new notification is sent, and the need and `held:` show only the new reason.
- **AC-264.5** Given a caller hold, when it is cleared, either by `cplat dispatch resume <item>` or by the command's clear form, then the item no longer appears in `cplat needs` and `cplat next`, the next dispatcher cycle judges it as before the hold, and no notification is sent for the clearing. Given the same item and reason held again after a clear, then it is notified again as a new hold. Clearing an item that has no caller hold exits 0 and changes nothing.
- **AC-264.6** Given an open caller hold, when the daily digest goes out, then it lists the item and the caller's reason under Held, as long as the hold stands; a cleared hold is no longer listed.
- **AC-264.7** Given an empty reason, a reason longer than 500 characters, an item that is neither a spec id nor an issue number, a spec id that does not exist in the repo, or a directory that is no platform repo, when a caller raises a hold, then the command exits 1 with one line naming the problem, records no hold and sends nothing.
- **AC-264.8** Given the release that ships this spec, when `cplat needs --json` and `cplat next --json` run, then both still carry `"schema": 1` and every field they carried before with the same meaning; the dispatcher's own `stuck` items keep their fields, values, meaning and notifications unchanged; a `notify.yaml` written before this spec, which names no `hold`, still loads and keeps its routing for every other kind; the page of public JSON outputs (spec 263) documents the kind `hold` as an addition, and the check of AC-263.3 passes.

## Non-goals

- An event stream of dispatcher and run events (waits for a later milestone, M2).
- A new notification channel: the kind `hold` goes through the existing channels of `notify.yaml`.
- Any dependency on, or knowledge of, a specific caller or the system that operates sdlc-foundry, in criteria, docs or code.
- A server, API, webhook receiver or daemon inside sdlc-foundry; callers run `cplat` themselves.
- Changes to how the dispatcher's own holds and needs notify.
- Stopping a running unit: a caller that wants that uses the existing pause or stop commands.
- Labels or comments on GitHub for a caller hold.
- Holds that travel between machines: a hold lives where the command ran, as the dispatcher's own steering does.
- Placing the command under `cplat ui`, which is removed in 6.0 (issue #1556).

## Assumptions

- **A1** sdlc-foundry does not depend on or know any particular caller; the command must be useful from a plain script on a laptop (affects all criteria) (decided in explore).
- **A2** This is the third M0 contract piece next to specs 262 and 263; any change to `cplat needs --json` or `cplat next --json` follows 263's rules: additions only, nothing existing changes meaning (affects AC-264.1, AC-264.8) (decided in explore).
- ~~**A3** The caller hold appears as the existing need kind `stuck`, told apart from the dispatcher's own by an added field, so that an owner's existing `notify.yaml` routing for `stuck` applies without change (other option: a new need kind `hold` with its own notification event, a 263 addition but a new kind in `notify.yaml`; affects AC-264.1, AC-264.3, AC-264.8).~~ Revised 2026-12-21: see A12.
- **A12** A caller hold is the new need kind `hold`; `stuck` keeps its meaning, and adding a kind is allowed under spec 263. `notify.yaml` gets the kind `hold`, routed by default to the same channels as `stuck` (affects AC-264.1, AC-264.3, AC-264.8) (decided by the user on 2026-12-21).
- **A4** A caller hold also stops the dispatcher from starting the item, like `cplat dispatch skip` (other option: a notice only, the dispatcher keeps starting the item; affects AC-264.2).
- **A5** A caller hold is cleared by `cplat dispatch resume <item>` or by the command's clear form; both do the same (other option: only the caller clears it; affects AC-264.5).
- **A6** One need per item: a new reason replaces the old one and notifies once; the dedup key is item plus reason, and a clear ends it, so the same reason after a clear notifies again (other option: one need per item and reason, several open at once; affects AC-264.4, AC-264.5).
- **A7** The command sends the notification itself, through the same dedup state the dispatcher's notification pass uses, so it works without a running dispatcher and nothing is sent twice (other option: record only and leave sending to the dispatcher's next pass; affects AC-264.3, AC-264.4).
- **A8** A failed channel does not fail the command: exit 0, the channel named, retried later; the hold is what the caller asked for and it was recorded (other option: exit non-zero when no channel delivered; affects AC-264.3).
- **A9** A spec id must exist in the repo; an issue number is accepted without reading GitHub, so the command works offline (other option: check that the issue is open on GitHub; affects AC-264.7).
- **A10** A reason is one line of 1 to 500 characters (other option: no limit; affects AC-264.7).
- **A11** A unit already running when the hold is raised continues; the hold applies to the next start (other option: stop it at its next checkpoint; affects AC-264.2).
- Decided by the user (2026-12-22, stop of spec-264.1): task t6 is built and green but uncommitted: git cannot commit because /Users/eike/Dev/sdlc-foundry/.git/worktrees/sdlc-foundry-spec-264/index.lock exists (no git process of this worktree is running; remove the stale lock, then commit the working tree as feat(264): cplat needs lists hold items (t6))
The platform checkout /Users/eike/Dev/sdlc-foundry-dispatch-main is at 107c97fd, 1 commits behind origin/main: fixes merged since are not in this run. Answer: "Yes, go ahead: the stale index.lock (22:56) is removed; no git process held it. Commit the working tree as 'feat(264): cplat needs lists hold items (t6)' and continue the build."
- Decided by the user (2026-12-22, stop of spec-264.2): verification unit: cplat quiet test-fast (pid 29745) has run over 36 min without result (earlier runs took 1-2 min); the diagnose agent was denied Bash and found nothing; check the process and the newest log in ~/.cache/sdlc-foundry/logs/sdlc-foundry-spec-264/, kill it if hung, then rerun the verification unit Answer: "Yes, go ahead: verify with the tests that name this spec's criteria and the tests of the files you changed only (cplat spec trace for the list; run them directly with a timeout), plus cplat quiet quality, and do not wait on a full local cplat quiet test-fast. The full local runs hang on random tests on this machine (being diagnosed separately; not caused by this spec), and CI runs the full suite on the PR before anything merges. Then continue to the PR and land."

## Notes for the architect

- The dispatcher's `stuck` need already carries `reason` and a resolving `command`, and is notified for repos linked to a system too; a `hold` need can follow the same shape, and the kind lists of the inbox, the notification pass and the digest must include `hold`.
- The dispatcher's holds live in its steering state per repo; `cplat dispatch skip` and `resume` already write and lift them.

## Open questions

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 amended: the user chose a new need kind `hold` instead of `stuck` (A3 revised, A12); AC-264.1, AC-264.3 and AC-264.8 reworded, "no new kind" removed from the non-goals
- 2026-12-21 approved
- 2026-12-21 building
- 2026-12-22 answer to the stop of spec-264.1 approved by the user: "Yes, go ahead: the stale index.lock (22:56) is removed; no git process held it. Commit the working tree as 'feat(264): cplat needs lists hold items (t6)' and continue the build."
- 2026-12-22 answer to the stop of spec-264.2 approved by the user: "Yes, go ahead: verify with the tests that name this spec's criteria and the tests of the files you changed only (cplat spec trace for the list; run them directly with a timeout), plus cplat quiet quality, and do not wait on a full local cplat quiet test-fast. The full local runs hang on random tests on this machine (being diagnosed separately; not caused by this spec), and CI runs the full suite on the PR before anything merges. Then continue to the PR and land."
- 2026-12-22 done
- 2026-12-23 back to building: re-plan after a land conflict (spec 266)
- 2026-12-23 done
