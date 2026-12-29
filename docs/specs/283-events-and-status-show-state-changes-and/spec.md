---
spec_id: 283-events-and-status-show-state-changes-and
title: Events and status show state changes and progress
status: approved
priority: P1
shape: platform
explored: true
---

# 283 — Events and status show state changes and progress

## Problem

A viewer of the platform's state, for example a dashboard, reads the full state once with `cplat dispatch status --json` and then has no signal that something in it changed. Spec 282 adds events only for things that finished, so a started run, a pause, a new queue or a stop that needs a person shows only when the viewer polls. A unit on a remote slot (spec 265) shows nothing at all while it builds: the slot reports once, at the end, and until then nobody can tell a busy slot from a dead one before the lease runs out hours later.

This spec builds on spec 282 (the event list) and spec 272 (the status rows), and is built after both.

## Stories

- As the author of a viewer, I want a short event when the platform's state changes, so that I read the state again only then and do not poll it.
- As an owner with remote slots, I want to see which step a remote unit is at and when it was last heard of, so that I can tell a working slot from a silent one before its lease ends.
- As the author of a script that runs slots, I want one small progress document that I carry like the claim and the outcome, so that progress needs no new connection between machines.

## Acceptance criteria

Words used below. **Event list**, **event**, **position**, **follow** and **gap** are as in spec 282; an event here also says that something changed. **Claim**, **outcome**, **build command**, **report command** and **lease** are as in spec 265. A **unit** is a dispatcher unit, local or remote. The **progress** of a run or unit is its phase and its plan tasks: `phase` is one of `plan`, `tests`, `build`, `verification`, `pr`, `land` or `deploy`; `tasks` is `{done, total}`, or null without a plan (a fix is in phase `build` without tasks). The **progress document** is the JSON document a slot writes while it builds. The **progress command** takes it on the dispatcher's machine, for example `cplat dispatch progress-claim <file>`; names and flags are the architect's choice.

State change events.

- **AC-283.1** Given the release that ships this spec, when `cplat events` prints one of the new kinds, then the line has exactly the event fields of AC-282.2 with `schema` 1, `run_kind` null, and `outcome` and `ref` as follows: `run-started` (`started`; the run id or claim id), `progress-changed` (`changed`; the run id or claim id), `dispatcher-paused` (`pause` or `drain`; null), `dispatcher-resumed` (`resumed`; null), `queue-changed` (`changed`; null), `need-opened` (`opened`) and `need-closed` (`closed`), both with the need's item (`#<n>` or the spec id) or null. It carries no phase, task count, need kind or reason. `--kind` accepts the new kinds, and the page of public JSON outputs lists them.
- **AC-283.2** Given a platform run on this machine of a kind that writes `run-ended` (AC-282.6), when its start is recorded, then one `run-started` event with its run id is written. Given the claim command, when it hands out a claim, then one `run-started` with the claim id as `ref` is written. A run id or claim id never gets a second one, and a claim command that hands out nothing writes none.
- **AC-283.3** Given a run on this machine or a remote unit, when its recorded phase or its number of done or total tasks changes, then one `progress-changed` event is written for that change. Recording the same phase and tasks again writes none.
- **AC-283.4** Given a dispatcher that is not paused, when it is paused or set to drain, then one `dispatcher-paused` event is written by that command; a change from pause to drain or back writes one more, and repeating the same command writes none. When the pause or drain is lifted, by `resume` or by a new start of the dispatcher, then one `dispatcher-resumed` is written; lifting nothing writes none. Neither needs a running loop.
- **AC-283.5** Given a queue the dispatcher recorded, when a cycle records it again, then one `queue-changed` event is written only if the waiting items, their order, or the name of the reason one of them waits for (AC-272.5) differ from the last record. 100 cycles in which only times, percentages or other numbers in the reason texts change write none, and one cycle never writes two.
- **AC-283.6** Given a need of a kind that `needs you` lists (AC-272.7: `approve`, `answer`, `escalation`, `stuck`, `budget`, `triage`, `hold`), when the dispatcher first records it as open, then one `need-opened` event is written; when that need is answered or otherwise no longer open, one `need-closed`. Later cycles, reminders and a failed notification write no further event for the same need. When the needs cannot be read (for example GitHub does not answer), neither kind is written for the needs in question until they can be read again. These events send nothing to a person.

Progress from a remote slot.

- **AC-283.7** Given a build command that is told to write a progress document, when the build starts, at each change of phase or tasks, and every 5 minutes without one, then it replaces that file as a whole, so that a reader never sees half a document. The document has exactly `schema` (integer 1), `claim_id`, `admission_value` (copied from the claim, as AC-265.12 asks of every later call), `at` (UTC time with milliseconds, later than in the document before), `phase` and `tasks`; it holds no log line, code, title, path or credential, and the build sends it nowhere. Given a file that cannot be written, then the build goes on, prints one line `note: progress not written: <cause>` on stderr, and its outcome and exit code are the same as without a progress document.
- **AC-283.8** Given a claim that builds with its lease running, when the progress command gets a valid progress document whose `at` is later than the last accepted one, then it exits 0, stores the phase and tasks and sets **last heard** to the present time of the dispatcher's machine. Given a document that is not later, then it exits 0 with `older progress ignored: <claim_id>` and changes nothing, last heard included, so a late, repeated or out-of-order report never moves progress back.
- **AC-283.9** Given a progress document for a claim whose outcome was accepted or whose lease ran out, when the progress command runs, then it exits 3 with `stale claim <claim_id>: progress ignored`. Given an unknown claim or one of another repo, another `schema` number, a document above 64 KiB, a missing or malformed field, a phase outside the list, `done` above `total`, or an `admission_value` that differs from the claim's, then it exits 1 and names the problem without printing the `admission_value`. In all these cases it stores nothing and writes no event. A field it does not know is ignored and not stored. The page of public JSON outputs lists the progress document with its own `schema` number, and the check of AC-263.3 and AC-263.4 covers it.
- **AC-283.10** Given a remote unit that builds, when `cplat dispatch status` runs, then the line after its row (AC-272.2) reads `    last heard HH:MM: task 3 of 7, phase tests` (the number is `done` + 1, at most `total`; without tasks only `phase <phase>`), or `    no progress reported` when none was accepted. No percentage is shown. `status --json` adds `progress` (`{phase, tasks}`, or null when unknown) to every local unit and remote row, and `last_heard` (a time or null) to every remote row; all other fields keep their meaning, and the page lists the new ones.

Unchanged.

- **AC-283.11** Given a remote unit for which no progress is reported, reports are refused, or the last one is hours old, when its lease runs or its outcome is reported, then the lease end, slots, restarts, retry and `stuck` counts, needs and notifications are the same as without this spec: last heard never extends, shortens or ends a lease and never stops, restarts or reassigns a unit. The claim and outcome documents, and what `cplat dispatch wait` prints and when it returns, are unchanged too. (guard)

## Non-goals

- Carrying progress between machines: the caller does it, as with claims and outcomes. The platform offers no transport and names no consumer.
- Usual durations, estimates, percentages and a timeline of past events: they are the viewer's.
- Notifying a person from an event, or raising a need for a silent slot.
- Renewing a lease, or stopping or moving a remote unit, because of its progress.
- Events for the watchdog needs `idle` and `slow` (spec 271): they are not in the status list `needs you` that a viewer reads.
- What spec 272 already delivers: the slot table, the queue with its reasons and `needs you`.

## Assumptions

- **A1** An event only says that something changed; the reader reads the stored state again (affects AC-283.1 to AC-283.6) (decided in explore).
- **A2** No notification to a person comes from these events (affects AC-283.6) (decided in explore).
- **A3** Usual durations and a timeline of past events are left to the viewer (affects AC-283.1, AC-283.10) (decided in explore).
- **A4** The platform names no consumer and offers no transport between machines; the caller carries progress documents as it carries claims and outcomes (affects AC-283.7, AC-283.8) (decided in explore).
- **A5** "Phase changed" covers a finished task too, under one kind `progress-changed`, so a viewer can show steps inside a long phase (other option: a `phase-changed` event for the phase only; affects AC-283.3).
- **A6** `outcome` is a fixed word per kind and `run_kind` stays null, so no field of spec 282's line changes its type or meaning (other option: `run-started` also names its `run_kind`; affects AC-283.1).
- **A7** Queue and need events follow what the dispatcher records; when nothing runs that records it, no event comes, and the next record writes the difference (other option: `status` works the changes out itself; affects AC-283.5, AC-283.6).
- **A8** The slot writes a progress document only when told to, so a script written for spec 265 finds no new file (other option: always, beside the outcome; affects AC-283.7).
- **A9** The document is also renewed every 5 minutes inside a long step; otherwise a healthy slot would look silent during a long task. A renewal writes no event (other option: only at each step; affects AC-283.3, AC-283.7).
- **A10** Reports are ordered by the slot's own time `at`, not by a counter, because a counter would start again when a build is repeated (other option: a counter; affects AC-283.7, AC-283.8).
- **A11** Last heard is the time the dispatcher's machine accepted the report, so clocks that differ do no harm (other option: the slot's `at`; affects AC-283.8, AC-283.10).
- **A12** The limit is 64 KiB, because an `admission_value` of 4096 characters may take 48 KiB when escaped (other option: a smaller limit without the value; affects AC-283.9).
- **A13** Last heard stands on its own line below the remote row, so the row's cells stay as AC-272.2 defines them (other option: change the row and supersede part of AC-272.2; affects AC-283.10).
- **A14** Local units get the same `progress` field in `--json`, so a viewer reads one field for both; their text row stays as in spec 272 (other option: remote rows only; affects AC-283.10).

## Notes for the architect

- `phase` in `status --json` keeps its values (`building` and `landing` for a remote row); the finer phase words are in `progress` only. They follow the steps of an unattended run (plan, red tests, tasks, verification, land) and the ship phases after the build.
- The dispatcher already records a `started` entry among the events `cplat dispatch wait` reads; the new events must not reach that command.
- ADR-170 speaks of two documents and of progress on the unit's branch. That progress is the work itself and stays there; the progress document is a third document for display only, so the ADR needs an addition.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-27 created
- 2026-12-27 priority P1 proposed: P1: normal bug or feature
- 2026-12-27 approved
