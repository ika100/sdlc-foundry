---
spec_id: 265-remote-slots-claim-and-report-dispatcher
title: Remote slots claim and report dispatcher units
status: building
priority: P1
shape: platform
explored: true
---

# 265 — Remote slots claim and report dispatcher units

## Problem

The dispatcher (spec 167) runs every unit as a headless session in a worktree on its own machine. An owner who wants units built elsewhere, in containers or on a second machine, cannot do that today. They would have to give up the dispatcher's budget, holds, answers, notifications and run records, or copy them. Progress is also lost with the machine: a ship's checkpoint and the answers to its stops live only in the local worktree, so no other machine can resume an escalated or paused unit. The motivation is the wish to operate an instance of the platform by another system (issue #1503, milestone M0, next to specs 262, 263 and 264). sdlc-foundry knows nothing about that system, and remote slots must work just as well from a plain script, for example a laptop dispatcher with a second machine as a slot.

## Stories

- As an owner, I want a slot on another machine to take the next unit from my dispatcher, so that budget, holds and needs stay in one place while the work runs elsewhere.
- As an owner, I want every unit's progress on its branch on GitHub, so that any fresh slot can resume a unit after a stop, a pause or a lost machine.
- As the author of a script that runs slots, I want two documents with a fixed schema, one to start a unit and one to report it, so that I can carry them between machines by any means I like.

## Acceptance criteria

Words used below. The **claim command** runs on the dispatcher's machine and hands out one unit, for example `cplat dispatch claim`. The **build command** runs on the slot's machine and builds one claimed unit, for example `cplat dispatch build-claim <file>`. The **report command** runs on the dispatcher's machine and takes a unit's outcome, for example `cplat dispatch report-claim <file>`. Names and flags are the architect's choice. A **claim** is the JSON document the claim command prints; an **outcome** is the JSON document the build command writes. Both carry a top-level integer `"schema": 1`. A **remote slot** is a slot taken by a claim that has no outcome yet and whose lease has not run out. **Credentials only from the environment** is as in spec 262. The caller carries claims and outcomes between machines itself.

Claiming.

- **AC-265.1** Given a repo with a valid dispatch policy, a ready candidate, a free slot and no budget or plan limit holding, when the claim command runs, then it exits 0 and prints a claim with `schema`, `claim_id`, `repo`, `item`, `kind` (`fix` or `ship`), `branch`, `task` (the orchestrator command a local unit would run), the per-unit budget and loop guard a local unit would get, `lease_expires_at`, `resume` (true when the branch already exists on GitHub), `resume_commit` (the exact commit to resume from: the head the last outcome reported, or the newest answer commit the dispatcher pushed on top of it; null when `resume` is false), `admission_value` (AC-265.12, or null) and, for a `fix` unit, `issue` (AC-265.13). The item is claimed on GitHub as for a local unit (AC-167.6), the claim takes one of `slots`, and `cplat dispatch status` shows it as `remote: <claim_id> <item> (lease until <local time>)`. No worktree and no process is started on the dispatcher's machine. A second claim, or a local cycle, sees the item as `held: claimed`.
- **AC-265.2** Given no ready candidate, no free slot (local units and remote slots counted together), a budget, plan or usage-limit hold (AC-210.3, AC-210.6 to AC-210.8, AC-262.8), or a paused or draining dispatcher, when the claim command runs, then it exits 0 and prints a document with `schema`, `"claim": null` and `reason`, the same reason `cplat dispatch start --once` would print after `no starts:`, and claims nothing. Given a repo without a policy, or mode `cost` without a daily limit, it exits 1 as `start` does (AC-210.1).
- **AC-265.12** Given an admission step set up on the dispatcher's machine, when the claim command is about to hand out an item, then it asks the step first, passing the item. Given a decline, the item is not handed out, gets no GitHub claim, takes no slot, counts toward no retry, lost-lease or `stuck` limit and stays ready; the claim command goes on to the next ready candidate, and with none left prints `"claim": null` with `reason` `declined by admission: <item>`. Given an approval with a value (an opaque string of at most 4096 characters), the claim carries it as `admission_value`, and every later call for that claim must present it (AC-265.8). Given no admission step, every item is approved without a value. The step works from a plain script.

Building on the slot.

- **AC-265.3** Given a claim on a machine without a terminal, with credentials only from the environment and without a checkout of the repo, when the build command runs, then it fetches the repo from GitHub and checks out exactly the claim's `resume_commit` on the unit's branch (creating the branch from the default branch when `resume` is false), runs the claim's `task` with the claim's per-unit budget and loop guard, pushes the branch to GitHub at every checkpoint, stops before any merge, writes an outcome and exits 0. The outcome has `schema`, `claim_id`, `admission_value` (copied from the claim), `head_commit` (the branch head it pushed last, or null), `outcome` (`ready-to-land`, `done`, `escalated`, `unfinished` or `usage-limit`), `pull_request` (or null), `usage` (tokens per kind, model and reported cost), `readings` (as AC-262.1, or null), `reset_at` (for `usage-limit`, or null), `escalation` (`cause` and `reason`, or null) and `run_record`. Given a missing credential, a claim with another `schema` number, a malformed claim, or a `resume_commit` the branch on GitHub does not contain, it exits 1 naming the problem, writes no outcome and pushes nothing.
- **AC-265.4** Given a unit that ended `escalated`, `unfinished` or `usage-limit` on one slot, and whose answers were given since (AC-265.5), when a new claim for that item is built on another machine with no files from the first one, then it resumes from the claim's `resume_commit` fetched from GitHub: the ship checkpoint and the answers are there, tasks the checkpoint marks done are not run again, the claim shows `resume: true`, and the slot reads nothing from the run store.
- **AC-265.5** Given an item whose last unit was built by a remote slot and stopped with a question, when `cplat dispatch answer <item> --answer TEXT` runs on the dispatcher's machine, then the answer is committed with sign-off to the unit's branch on GitHub, in the same place and wording a local unit's answer gets, without a local worktree; the `answer` need closes, and the item is judged ready again once every question has an answer, as for a local unit.
- **AC-265.6** Given a session on the slot that ends with the usage-limit message (any message spec 184 recognises), when the build command handles it, then it pushes the branch, ends without waiting, and writes the outcome `usage-limit` with the reset time it names (or null without one), instead of pausing as in AC-184.1.
- **AC-265.13** Given a claim for an issue item, when it is printed, then its `issue` holds `number`, `title`, `body` and `sha256` (the SHA-256 of the UTF-8 title, a newline and the body) of the text frozen at triage as the dispatcher's machine supplies it; when the build command runs it, then it builds from that text only, makes no read of the live issue on GitHub, and exits 1 without building when the `sha256` does not match the title and body.

Reporting.

- **AC-265.7** Given a claim and its outcome, when the report command runs, then it exits 0, books the unit's usage into today's ledger exactly as for a local unit (in mode `cost` the reported cost, else priced from the price table, AC-210.3), records the outcome's `readings` with their own time as headless readings (AC-262.1), writes the `run_record` to the run store (or its local buffer), releases the GitHub claim and frees the slot. Then it acts on the outcome as for a local unit: `ready-to-land` lands the pull request under the dispatcher's merge lock as a fix unit's pull request is landed, holding no build slot; `done` records the delivery; `escalated` labels `needs-decision`, comments and raises the `escalation` need and its notification (AC-167.8); `unfinished` makes the item ready again, and the second `unfinished` in a row ends it as `stuck` with the `stuck` need (AC-167.8); `usage-limit` holds starts until the reset as in AC-210.8 and leaves the item ready after it. When the booked usage reaches a daily or monthly limit, the dispatcher raises the `budget` need once per day or month, notified once, exactly as for local units (AC-210.3); no need of the kind `hold` is raised for any of these.
- **AC-265.8** Given a claim whose lease ran out without a report, when the next claim command, cycle, `plan` or `status` runs, then the slot is free, the GitHub claim is released, the end counts as `unfinished` (AC-265.7), and a second lost lease in a row for the same item ends it as `stuck` with the reason `slot lost twice`, one `stuck` need and one notification, routed as the dispatcher's own `stuck` needs are; `status` shows `lease expired: <claim_id>`, and the day's total in `plan`, `status` and `report` shows `usage unknown` for that unit; the unknown usage never holds starts. When an outcome for that claim is reported later, then the report command exits 3 with `stale claim <claim_id>: usage booked, outcome ignored`, books the usage and writes the run record, and changes no item, label or need. Given an outcome for a claim the dispatcher never issued or issued for another repo, with another `schema` number, malformed, or whose `admission_value` is missing or differs from the claim's, it exits 1 naming the problem, books nothing and changes nothing. Given an outcome already reported, it exits 0 with `already reported: <claim_id>` and books nothing twice.

Unchanged and proven.

- **AC-265.9** Given a repo where the claim command never ran, when the dispatcher runs local units, then their start, land, budget, steering and notifications behave as before this spec; `cplat dispatch plan --json` and `status --json` keep `"schema": 1` and every field with the same meaning, and the remote slot fields are additions only (spec 263). (guard)
- **AC-265.10** Given two separate state directories standing for the dispatcher's machine and a slot's machine, a fake GitHub and faked model calls, when an automated test runs a plain script that claims on one side, copies the claim as a file, builds on the other side, copies the outcome back and reports it, then a fix unit reaches a merged pull request; a second run in which the unit escalates, is answered and is built again from a fresh slot directory also reaches a merged pull request, with no checkpoint task run twice.
- **AC-265.11** Given the platform's documentation, when a reader opens the page of public JSON outputs (spec 263), then it also lists the claim and the outcome documents, each with its own current `schema` number and every field with type, nullability and meaning in one line, under the same rules as the six outputs (AC-263.2); and given a claim and an outcome produced from test fixtures, when the check of AC-263.3 and AC-263.4 runs, then it covers both documents the same way. Once this spec ships, this extends AC-263.1's "exactly the six outputs" by these two documents.

## Non-goals

- A network service, API, webhook receiver or daemon inside sdlc-foundry: claim and report run on the dispatcher's machine, build on the slot's.
- Choosing or providing a transport between machines: the caller carries claims and outcomes by its own means.
- Container images, Kubernetes manifests or provisioning of slot machines.
- An event stream of dispatcher and run events (waits for a later milestone, M2).
- Changes to local slots' behaviour.
- Minting or passing GitHub or Claude credentials to slots: a claim never contains a credential.
- Stopping a running remote unit from the dispatcher (pause, stop or a caller hold reach it only at its next claim).
- Renewing a lease while a unit builds.
- Any dependency on, or knowledge of, a particular caller or the system that operates sdlc-foundry, in criteria, docs or code.

## Assumptions

- **A1** Pull model: the claim command hands out the next unit, the build command builds it on the slot, the report command takes the outcome with usage and run record; budget, holds, escalations, answers, notifications and the run store stay with the dispatcher (affects AC-265.1 to AC-265.8) (decided in explore).
- **A2** Progress lives on the unit's branch on GitHub: every checkpoint pushes the branch with the ship checkpoint and answers, so a fresh slot resumes from GitHub (affects AC-265.3, AC-265.4, AC-265.5) (decided in explore).
- **A3** sdlc-foundry stays without a server or network API; claim and report run on the dispatcher's machine, the caller carries the documents, and the build command uses credentials only from the environment (affects AC-265.1, AC-265.3, AC-265.7) (decided in explore).
- **A4** sdlc-foundry knows no particular caller; the mode works from a plain script (affects all criteria, AC-265.10) (decided in explore).
- **A5** This is an M0 contract piece next to specs 262, 263 and 264; changes to the six public outputs are additions only and keep `schema` 1, and the claim and outcome are new public documents with their own `schema` number starting at 1 (affects AC-265.1, AC-265.3, AC-265.9) (decided in explore).
- **A6** A remote slot counts against the same `slots` as local units; local and remote slots mix, and a running local loop fills whatever slots claims leave free (other option: a separate `remote_slots` policy key; affects AC-265.1, AC-265.2).
- **A7** The mode is opt-in by use: no policy key turns it on, so the policy keys of AC-210.1 stay as they are (other option: a policy key that reserves slots for remote use; affects AC-265.1, AC-265.9).
- **A8** A claim's lease lasts 360 minutes by default and can be set per claim between 30 and 1440 minutes; there is no renewal (other option: a renewal through an interim report; affects AC-265.1, AC-265.8).
- **A9** An expired lease frees the slot and counts as an `unfinished` end, so the second loss in a row makes the item `stuck` (other option: an expired lease never counts; affects AC-265.8).
- **A10** A report for an expired claim exits 3, books its usage and stores its run record, because the money was spent, but changes no item; an unknown or malformed outcome exits 1; a repeated report exits 0 and books nothing (other option: refuse stale reports entirely; affects AC-265.8).
- **A11** A claim with nothing to hand out exits 0 with `"claim": null` and the `no starts:` reason, so a polling script tells "nothing to do" from an error by exit code (other option: a distinct exit code; affects AC-265.2).
- **A12** Remote units of both kinds stop before merge and the dispatcher lands their pull requests under its machine-wide merge lock, because that lock does not reach other machines (other option: the slot lands itself as a local ship unit does; affects AC-265.3, AC-265.7).
- **A13** On a usage-limit message the build command ends and reports `usage-limit` instead of pausing inside the slot, so the dispatcher holds starts at once and no slot machine idles for hours (other option: pause in the slot as AC-184.1; affects AC-265.6, AC-265.7).
- **A14** The run record travels inside the outcome and the report command writes it to the dispatcher's run store, so the slot needs no run-store credential (other option: the slot writes to the run store itself; affects AC-265.3, AC-265.7).
- **A15** In mode `plan` the readings a slot's headless runs record travel back in the outcome and go into the dispatcher's reading store with their own time; the newest reading wins as in AC-262.2 (other option: ignore remote readings and pace by the estimate; affects AC-265.7).
- **A16** A paused or draining dispatcher hands out no claims; remote units already running go on to their end, since the dispatcher cannot reach them (other option: none without a network channel; affects AC-265.2).
- **A17** When a lease expires with no report, the day's total shows `usage unknown` for that unit and starts are never held for it (affects AC-265.8) (decided by the user on 2026-12-21).
- **A18** The claim and outcome documents are documented on spec 263's page, which spec 265 extends; spec 263 itself is not edited, stays approved and is built first (affects AC-265.11) (decided by the user on 2026-12-21).
- **A19** Before an item is handed out, the dispatcher's machine may approve or decline it through an admission step; a decline does not count as an attempt and the item stays ready; an approval may attach an opaque value the slot must present on every later call for that item, else the call is refused and nothing changes; the mechanism is the architect's choice and works from a plain script (affects AC-265.1, AC-265.3, AC-265.8, AC-265.12) (decided by the user on 2026-12-21).
- **A20** An issue item's claim carries the issue title and body frozen at triage, as the dispatcher's machine supplies them, with a SHA-256; the slot builds only from that text and never reads the live issue (affects AC-265.1, AC-265.13) (decided by the user on 2026-12-21).
- **A21** Progress stays on the unit's branch on GitHub, and the claim names the branch and the exact commit to resume from, so the slot fetches exactly that and never reads the run store (affects AC-265.1, AC-265.3, AC-265.4) (decided by the user on 2026-12-21).
- **A22** Remote units use the existing need kinds: a reached limit is a `budget` need as for local units, and a unit whose lease is lost twice is `stuck` with the reason `slot lost twice`, each notified once; no `hold` kind for them and no change to how the dispatcher's own holds notify (affects AC-265.7, AC-265.8) (decided by the user on 2026-12-21).
- **A23** When no admission step is set up, every item is approved without a value; when the dispatcher's machine supplies no frozen issue text, the claim command freezes the issue's title and body as they stand at claim time (other option: refuse to hand out an issue without supplied text; affects AC-265.12, AC-265.13).
- **A24** A declined item makes the claim command try the next ready candidate rather than stop (other option: return `claim: null` at the first decline; affects AC-265.12).
- **A25** An admission value is an opaque string of at most 4096 characters, and the outcome carries it back, copied from the claim, so the report command can compare (other option: a separate argument of the report command; affects AC-265.3, AC-265.8, AC-265.12).

## Notes for the architect

- Answers are written into the unit's worktree spec and read from the ship state in the worktree's git dir today; that state is not on the branch, so a remote slot would lose it (AC-265.4, AC-265.5).
- Usage goes into the day's ledger of the dispatcher's state (units, agent, usd, agent_usd); a remote unit's booking can reuse the local booking path.
- Spec 262 lists "pacing across several machines" as a non-goal; A15 brings one subscription's readings back to the dispatcher's store and does not pace across dispatchers.
- AC-184.8 counts local runs per machine; the dispatcher must add its outstanding claims to that count so `slots` holds across both.

## Open questions

- ~~A unit whose lease ran out and never reports leaves its usage unknown. May the dispatcher go on starting units without counting that spend? (suggested: yes, show `usage unknown`, never hold starts; affects AC-265.8)~~ Answered 2026-12-21: yes; the day's total shows `usage unknown` and starts are never held for it; AC-265.8, A17.
- ~~"The claim and outcome documents are documented on spec 263's page" contradicts AC-263.1 and AC-263.2: which holds? (suggested: the new rule holds; affects AC-263.1, AC-263.3 and a new criterion)~~ Answered 2026-12-21: the same page, extended by spec 265; spec 263 is not edited and stays approved; AC-265.11, A18.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-21 created
- 2026-12-21 priority P1 proposed: P1: normal bug or feature
- 2026-12-21 amended: both open questions answered by the user (lost usage shown as `usage unknown`, never holds starts: AC-265.8, A17; the claim and outcome documents go on spec 263's page: new AC-265.11, A18)
- 2026-12-21 amended: new requirements from the user: admission step (AC-265.12, A19), frozen issue text (AC-265.13, A20), exact resume commit (AC-265.1, AC-265.3, AC-265.4, A21), existing need kinds for budget and lost slots (AC-265.7, AC-265.8, A22); defaults A23 to A25
- 2026-12-21 approved
- 2026-12-22 building
