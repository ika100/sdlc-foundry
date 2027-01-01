---
spec_id: 282-local-events-tell-a-waiting-session-when
title: Local events tell a waiting session when something finishes
status: done
priority: P1
shape: platform
explored: true
---

# 282 — Local events tell a waiting session when something finishes

## Problem

A session or script that waits for something the platform does has no common signal that it finished. It polls, or it waits on a signal that means something else. On 2026-12-27 a release waited 1 h 40 min after the dispatcher's drain had finished (#1762, fixed separately). The dispatcher already numbers its events, but they cover only its units and share one "seen" flag, so one reader's look hides an event from every other reader.

## Stories

- As a waiting session, I want to stop until the event I need arrives, so that I go on within seconds and do not poll or wait on the wrong signal.
- As the author of a script, I want to follow the platform's events as JSON lines from my own position, so that I miss nothing between two runs and disturb no other reader.

## Acceptance criteria

Words used below. The **event list** is the numbered list of events on one machine, one per state directory, for all repos. An **event** says that something finished. A **position** is an opaque string that names an event list and a place in it. The **follow** is `cplat events --follow`. A **control line** is a printed line that is no event: `start` or `gap`.

Reading.

- **AC-282.1** Given a follow without `--after`, when it starts, then it prints one control line with `kind` `start` and the current position, prints no older event, and prints every event written from then on as one JSON object per line, in number order, within 5 seconds of its being written.
- **AC-282.2** Given any line `cplat events` prints, when a reader parses it, then it is one JSON object with `schema` (integer 1), `kind` and `position`; an event also has `list` (the id of the event list), `seq` (its number), `at` (UTC time), `repo` (`owner/name` or null), `ref` (the run id, claim id, pull request number or release tag as a string, or null), `run_kind` (for `run-ended`, else null) and `outcome`. It holds no other text: no reason, title, log line or command. The page of public JSON outputs (spec 263) lists these fields, the kinds and the outcomes under its rules, and the check of AC-263.3 and AC-263.4 covers them; this extends AC-263.1's "exactly the six outputs" as AC-265.11 did. The page also states that a release may add event kinds without a new `schema` number and that readers ignore kinds they do not know.
- **AC-282.3** Given events written while no reader ran, when two readers each run `cplat events --after <position>` with the position of the last line they printed, then each gets a `start` line and exactly the retained events after its own position, whatever the other has read. With `--follow` the command then goes on as in AC-282.1. Without `--follow` it exits 0 after the last retained event, and without `--after` as well it prints all retained events.
- **AC-282.4** Given a position from which the reader cannot continue without a hole, when `cplat events --after <position>` runs, with or without `--follow`, then its first line is a control line with `kind` `gap` instead of `start`, it prints the retained events that match the filters, and it exits 3 at once without waiting. The line's `reason` is `expired` when an event after the position is older than 30 days and removed, and `replaced` when the position names another event list or a number above the newest one. An event list that is lost and recreated gets a new id, and a running follow whose list is replaced does the same within 5 seconds.
- **AC-282.5** Given a follow with `--kind <kind>` (repeatable) or `--repo <owner/name>`, when events arrive, then it prints only the matching ones. With `--once` it exits 0 right after the first event it prints. After `--timeout` seconds (default 540, 1 to 7200) it prints `TIMEOUT:` on stderr and exits 2. An unknown kind, a malformed position or a timeout out of range exits 1, names the allowed values and prints no line on stdout. Under `cplat headless` the follow is a wait of AC-202.3: it outlives its session and its result is handed to the next one.

Writing.

- **AC-282.6** Given a platform run on this machine that ends, when its end is recorded, then one `run-ended` event is written with its run id, `run_kind` and `outcome` (`done`, `escalated`, `failed` or `abandoned`). Runs that only wait (`wait`, `pr-wait`) and benchmark runs (AC-282.9) write none.
- **AC-282.7** Given a remote slot's claim (spec 265), when its outcome is accepted by the report command, then one `run-ended` event with the claim id as `ref`, `run_kind` `dispatch` and the reported `outcome` is written to the event list of the dispatcher's machine; after `ready-to-land` a second one follows when landing ends, with `done` or `escalated`. When the dispatcher finds the claim's lease run out (AC-265.8), it writes one with `outcome` `lost`. A refused, repeated or stale report writes none. Events written on the slot's machine stay there, and neither the claim nor the outcome document carries them.
- **AC-282.8** Given `cplat dispatch pause --drain`, when no local unit and no remote slot of that repo builds or lands any more, then one `drained` event with `outcome` `done` is written: at once when nothing runs at the time of the command, else by the cycle that sees the last one end. Without a running dispatcher loop the next `cplat dispatch plan` or `status` writes it. A drain ended by `resume` before that writes none, and one drain never writes two.
- **AC-282.9** Given a merge, release or benchmark handled by `cplat` on this machine, when it finishes, then one event is written: `pr-merged` with `outcome` `merged` once GitHub confirms a merge `cplat` made; `release-finished` with `done` or `failed` when `cplat platform release` or a `cplat component` or `cplat system` release wait sees the release published or failed; `benchmark-finished` with `done` or `failed`. A release that stops for a confirmation and a release wait that times out write none.
- **AC-282.10** Given 20 processes that each write 50 events at the same time, when all have ended, then the list holds 1000 more events with consecutive numbers, none twice and none missing. Given an event that cannot be written (for example a full disk or a read-only state directory), then the merge, release, run or drain it describes ends with the same result and exit code as without events, and prints one line `note: event not written: <cause>` on stderr.
- **AC-282.11** Given followers that have read any number of events, when `cplat dispatch wait` runs, then its exit codes, its output and which escalated and red events it has already shown are the same as before this spec. (guard)

## Non-goals

- Incoming webhooks, a server, a daemon or a network API.
- Notifying a person: no new need, desktop notice or GitHub comment comes from an event.
- Carrying events between machines, or sending them to any outside system.
- Merges made on GitHub's website or on another machine: they write no event here.
- Events for something that started, waits or fails half-way, and an event for a run whose process was killed before anything recorded its end; the reader's time limit covers that case.
- Changing existing waits to use events, and the fix of #1762.

## Assumptions

- **A1** Events are for waiting sessions and scripts only; they notify no person (affects AC-282.6 to AC-282.9) (decided in explore).
- **A2** Events are kept for 30 days and then removed (affects AC-282.3, AC-282.4) (decided in explore).
- **A3** An event only says that something changed. The stored state stays the truth, so a reader checks it after an event or a gap, and a lost or repeated event does no harm (affects AC-282.2, AC-282.4, AC-282.10) (decided in explore).
- **A4** The reader keeps its position and passes it with `--after`; `cplat` stores nothing per reader, so a crashed reader repeats an event instead of losing it (other option: `--reader <name>` with positions stored by `cplat`; affects AC-282.1, AC-282.3).
- **A5** One event list per machine, filtered with `--repo` (other option: one list per repo; affects AC-282.2, AC-282.5).
- **A6** A gap ends the command with exit 3 instead of waiting on, because the awaited event may be among the missing ones (other option: print the gap and go on; affects AC-282.4).
- **A7** A follow ends after 540 seconds by default and 7200 at most, like the other waits; a longer reader starts again from its position (other option: no limit unless asked; affects AC-282.5).
- **A8** The output is always JSON lines; `--json` is accepted and changes nothing (other option: a readable text form without `--json`; affects AC-282.2).
- **A9** The event lines become a public output with their own `schema`, and spec 263 is not edited, as with spec 265 (other option: keep them internal and free to change; affects AC-282.2).
- **A10** `drained` belongs to `pause --drain` only (other option: also when the queue runs empty; affects AC-282.8).
- **A11** Every run that ends writes its own event, nested ones too, and `run_kind` tells them apart (other option: only the outermost run; affects AC-282.6).
- **A12** For a remote unit `outcome` is the slot's own word (`ready-to-land`, `done`, `escalated`, `unfinished`, `usage-limit`) or `lost` (other option: map them to the four outcomes of local runs; affects AC-282.7).
- Decided by the user (2026-12-31, stop of spec-282.2): Re-plan the tasks touching scripts/cplat/cplat.py (build-replan, at most once per task) or hold until the other change on main is understood? Answer: "Decided by the maintainer: resolve the conflict of PR #1867 with main through the land re-plan of spec 266. Merge main, re-plan and rebuild the tasks that touch scripts/cplat/cplat.py and scripts/cplat/runs.py on top of main's code, keep main's behaviour and tests, settle the docs index files, never force-push; then verify and land once the checks are green."
- Decided by the user (2026-12-31, stop of spec-282.4): ship CI red twice on 120s pytest timeouts (test_178_seam passed alone in 33s; test_180_repo_rules AC-180.4 spec.trace failed alone at 124s); looks like machine load or a slow trace, needs a person to check the machine or run the test on main Answer: "Technical finding, no change of scope: the test_178_seam timeouts are not machine load. Their cause (#1918: the nested ship waited for the outer run's test workers) is fixed on main by #1920 (d75bba85), and this branch does not contain that commit. Bring current main into the branch first. PR #1867 also conflicts with main in docs/backlog.md only (the row of 276 was removed on main, the row of 282 is yours); the user decided on 2026-12-31 that this run resolves its conflicts itself. Then run the checks again and land. If test_180_repo_rules AC-180.4 still times out alone with main merged, stop and report its run time on main as well."
- Decided by the user (2027-01-01, stop of spec-282.5): May this session run git merge origin/main on the feature branch and resolve docs/backlog.md (keep 282 row, drop 276 row)? Answer: "Done by the user's word: main is merged into this branch (a8e7068b), the one conflict in docs/backlog.md is resolved, and the branch now contains #1920. No merge is needed in the session. Run the checks again and land PR #1867."

## Notes for the architect

- Build on the dispatcher's numbered events; the platform knows no message broker and no consumer by name.
- Today's dispatcher events sit in one state document per repo, with a `seen` flag that `cplat dispatch wait` needs.
- ADR-115: a new wait command must be listed with the wait commands; only the follow is one, not `cplat events` without `--follow`.

## Open questions

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-27 AC-282.2: new kinds may be added later, readers ignore unknown ones (decided by the person)
- 2026-12-27 approved
- 2026-12-29 building
- 2026-12-30 done
- 2026-12-31 answer to the stop of spec-282.2 approved by the user: "Decided by the maintainer: resolve the conflict of PR #1867 with main through the land re-plan of spec 266. Merge main, re-plan and rebuild the tasks that touch scripts/cplat/cplat.py and scripts/cplat/runs.py on top of main's code, keep main's behaviour and tests, settle the docs index files, never force-push; then verify and land once the checks are green."
- 2026-12-31 back to building: re-plan after a land conflict (spec 266)
- 2026-12-31 done
- 2026-12-31 correction C1 approved by the user: tests/cplat/test_282_events_dispatch.py (sha256 68e1099a8031c58cb9b0b0fa1f83cee3002bbe414b804c7ae189a5f7a8c5d21b)
- 2026-12-31 answer to the stop of spec-282.4 approved by the user: "Technical finding, no change of scope: the test_178_seam timeouts are not machine load. Their cause (#1918: the nested ship waited for the outer run's test workers) is fixed on main by #1920 (d75bba85), and this branch does not contain that commit. Bring current main into the branch first. PR #1867 also conflicts with main in docs/backlog.md only (the row of 276 was removed on main, the row of 282 is yours); the user decided on 2026-12-31 that this run resolves its conflicts itself. Then run the checks again and land. If test_180_repo_rules AC-180.4 still times out alone with main merged, stop and report its run time on main as well."
- 2027-01-01 answer to the stop of spec-282.5 approved by the user: "Done by the user's word: main is merged into this branch (a8e7068b), the one conflict in docs/backlog.md is resolved, and the branch now contains #1920. No merge is needed in the session. Run the checks again and land PR #1867."
