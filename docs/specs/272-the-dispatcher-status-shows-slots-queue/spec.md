---
spec_id: 272-the-dispatcher-status-shows-slots-queue
title: The dispatcher status shows slots, queue order and why
status: done
priority: P1
shape: platform
explored: true
---

# 272 — The dispatcher status shows slots, queue order and why

## Problem

The person who runs the backlog through the dispatcher cannot tell from `cplat dispatch status` what it is doing or why. On 2026-12-22 the dispatcher ran 1 of 4 slots for hours while 12 triaged fixes waited as `ready … queued`; the reason (the weekly pace band allowed 1 running unit) was visible only in `cplat dispatch plan --json` (issue #1609, whose comment asks that status print why a ready candidate does not start; also #1612). Today specs and fixes appear in separate lists, the queue is not shown in the order the dispatcher picks (`priority: [label:p0, label:bug, label:p1, spec-order, oldest]`), stopped units that need a person are mixed into `held`, and a unit stalled for hours looks the same as a busy one. Each of these cost hours of idle slots or unanswered stops before someone noticed.

## Stories

- As the person running the backlog, I want one terminal view with the slots, the queue in the order it is processed and, for every free slot and every queued item, why it waits, so that I see at a glance whether the dispatcher is held by a limit, by other work or by me.
- As the same person, I want what needs me listed apart from what merely waits, and units that have gone quiet marked, so that I act on the right thing first.
- As someone watching a long run, I want the view to redraw itself in the terminal, so that I can leave it open beside my work.

**Repos:** sdlc-foundry (the platform; the view reaches every repo that runs the dispatcher through `cplat`).

## Acceptance criteria

Words used below. The **view** is the text of `cplat dispatch status`. The **last cycle** is the dispatcher's most recent scheduling pass whose decisions it recorded. A **queued item** is a candidate that would start without a person acting once what it waits for clears (A4). The **waits-for reason** is the one reason the last cycle recorded for a queued item (AC-272.5). **Last activity** of a unit is the newest of: a write to its log, a commit on its branch, a change of its phase or task (A11).

- **AC-272.1** Given a running loop with `slots: 4`, one running unit, 12 queued items and `budget.mode: plan` whose pace band allows 1 running unit, when `cplat dispatch status` runs, then it exits 0 and the view starts with a header of these lines in order: `dispatcher: running (pid <n>)` (with `  [pause]` or `  [drain]` when set); the `plan usage:` or `cost today:` line as today; `starts: allowed`, or `starts: held: <the gate's text>` while a start hold applies (for example `starts: held: plan-window 83 % ≥ 80 %`, `starts: paused`, `starts: draining`); the slots line as today; and `idle: 3 of 4 slots free: pace band (at most 1 running)`. With free slots the idle line names the first reason that applies of: `paused`, `draining`, the waits-for name of the start hold (AC-272.5), `pace band (at most <m> running)`, `plan usage unknown: 1 unit until the first reading`, `ship_slots reached (<k> of <N>)`, `every ready item overlaps running work`, `nothing ready`; with no free slot there is no idle line. The view ends with one line `today (<day>): delivered <d> · escalated <e> · tokens <n> of <limit>` (` (raised for today)` appended when today's raise holds, `no limit set` for a missing limit), which takes the place of the `tokens today` line.
- **AC-272.2** Given running units, when the view is printed, then a slot table follows the header with the column heads `slot  item  name  kind  phase  tasks  since  tokens  last activity  pr` and one row per local unit in slot order: the item (`#<n>` or the spec number), the title of the issue or spec, `fix` or `ship`, the phase (a paused unit `paused (phase <p>, checkpoint <7 chars>)`), `<done>/<total>` tasks of the unit's plan or `-` without one, the start time `HH:MM`, tokens with thousands separators or `?`, the last activity `HH:MM`, and the pull request number or `-`. A remote claim (spec 265) is a row with slot `remote`, phase `claimed`, since the claim time, `-` for tasks, tokens and pr, and last activity `lease until HH:MM`. On a terminal narrower than a row, the name is shortened with `…` (to no fewer than 12 characters) so that each row fits the width, and no other cell is shortened; when the output is not a terminal, nothing is shortened.
- **AC-272.3** Given a running unit whose last activity is 31 minutes old, when the view is printed, then its last-activity cell reads `quiet 31 min` and the next line is `    log: <path of its log>`; given 29 minutes, the cell reads the time `HH:MM` and no log line follows. A paused unit, a remote row, and a unit whose recorded wait (ADR-082) still runs are never marked quiet; the cell of the last reads `waiting: <command>`. The marking raises no need and sends no notification.
- **AC-272.4** Given queued specs and fixes, an item pinned with `cplat dispatch prioritize` and the policy's `priority` rules, when the view is printed, then a section `queue (<n>):` lists specs and fixes in one list, numbered from 1, in the order the last cycle would try them: pinned items first, then the `priority` rules, filler-only items after all regular items; the order of the items `plan` lists as ready is the same. Each line reads `<pos>. <item>  <kind>  <name>  waits for: <reason>`.
- **AC-272.5** Given a queued item, when the view is printed, then its line shows exactly one waits-for reason, the first that applies in the order of the dispatcher's own decision, with these texts. Line limits: `pace`, `weekly target`, `5-hour stop`, `usage limit until HH:MM`, `daily budget`, `monthly budget`, `usage unknown`, `first reading`, `pace band (at most <m> running)`, `paused`, `draining`. Slots: `no free slot`, `ship slot busy (<item>)` (with `ship_slots` 1), `ship_slots reached (<k> of <N>)`. Other work: `overlaps (<unit>: <up to 3 paths>)`, `blocked (#<n> is open)`. Checks: `premise not yet checked` (a fix that takes a free slot at the next cycle), `filler only`. Given the same state, `plan` and the view never name different reasons for the same item.
- **AC-272.6** Given 14 queued items, when `cplat dispatch status` runs, then the queue section shows the first 10 lines followed by `  +4 more (cplat dispatch status --all)`; `cplat dispatch status --all` shows all 14 and no `more` line; with 10 or fewer queued items no `more` line appears.
- **AC-272.7** Given open needs of this repo and held items, when the view is printed, then a section `needs you (<n>):` lists each open need of the kinds `approve`, `answer`, `escalation`, `stuck`, `budget`, `triage` and `hold`, one line each `  <item>  <kind>  since HH:MM  <reason on one line>  → <command that resolves it>` (`needs you: nothing` when none), and a section `held (<n>):` lists the held items that are not queued, each `  <item>  <name>  held: <reason>` plus ` (<detail>)` when there is one. An item held as `needs-decision`, `stuck` or `needs-approval` appears under `needs you`, not under `held`; an item with a caller hold appears in both (AC-264.2).
- **AC-272.8** Given a terminal, when `cplat dispatch status --watch` runs, then it clears the screen and prints the view every 30 seconds, headed `every 30 s · updated HH:MM:SS · Ctrl-C to stop`, until Ctrl-C, which ends it with exit 0 and no traceback; it writes no file, makes no model call and reads no GitHub. Given output that is not a terminal, or `--watch` with `--json`, it exits 2 with one line `--watch needs a terminal (use cplat dispatch status or --json)` or `--watch cannot be combined with --json` and prints no view.
- **AC-272.9** Given the release that ships this spec, when `cplat dispatch status --json` runs, then it still carries `"schema": 1` and every field it carried before with the same meaning (`queue` and `held` included), and adds: `starts` (`allowed`, `text`), `idle` (`free`, `total`, `reason`, `text`, null without a free slot), `waiting[]` (every queued item regardless of `--all`, in queue order, with `position`, `item`, `kind`, `title`, `waits_for` = `{group: "line" | "slots" | "other-work" | "checks", reason, text}`), `needs_you[]` (`item`, `kind`, `since`, `reason`, `command`), `today` (`delivered`, `escalated`), and per `slots.units[]` and remote row `title`, `tasks` (`{done, total}` or null), `last_activity`, `quiet_minutes` (null when not quiet). The page of public JSON outputs lists the added fields and the check of AC-263.3 passes.
- **AC-272.10** Given the release that ships this spec, when `cplat dispatch status` runs, then it still prints, where they apply, the `release hold:` line, the `held by <command> (manual)` lines, `ship units: <k> of <N>` and its `(pace)` form (AC-270.1, AC-270.8), the `remote: <claim_id> <item> (lease until <local time>)` and `lease expired: <claim_id>` lines (AC-265.1, AC-265.8), the `escalated today (<n>):` section with `escalated: looping` (AC-202.6), the `watchdog:` line (AC-271.8), the warnings and hints (AC-210.4, AC-210.10), `usage unknown: <units>` (AC-210.3), `last cycle: <time>` and the platform line; and `cplat dispatch plan`, `cplat dispatch inbox` and `cplat needs`, text and `--json`, print what they printed before. (guard)
- **AC-272.11** Given mode `plan` and no reading at all from either origin, on any machine, when a cycle runs, then at most 1 unit runs at a time, no other limit of AC-210.6 to AC-210.8 being reached; `plan` shows `plan usage unknown: 1 unit until the first reading` for that unit and `held: plan usage unknown (waiting for the first reading)` for every other ready candidate; `status` shows `plan usage unknown: 1 unit until the first reading` in its header and `waits for: first reading` for every other queued item. As soon as a first reading is recorded, the next cycle paces by it as in AC-210.6. Given a newest reading older than 30 minutes without a calibration (AC-210.7), the same holds with `new reading` in place of `first reading` in these texts, so a dispatcher whose only readings come from its own units gets one again. Until its window resets, such an old reading counts as the least that is used: when it alone reaches a limit of AC-210.6, no unit starts and that limit is shown. This supersedes the no-reading and the stale-reading clause of AC-210.7. (replaces AC-262.8)

## Non-goals

- Any web or console UI, colours, a full-screen terminal program or mouse input: plain terminal text only (spec 122's console is frozen).
- Start-time or cost estimates per queued item.
- Raising a need or notification for a quiet unit: idle, slow and unanswered needs are spec 271's.
- Changing what the dispatcher schedules, in which order, or why: the view shows the decisions, it does not make new ones.
- Changing `cplat dispatch plan`, `cplat dispatch inbox` or `cplat needs` (which stays the view across all repos).
- Removing, renaming or changing the meaning of any `status --json` field.

## Assumptions

- **A1** `status --json` changes only by added fields, under spec 263's schema rules (affects AC-272.9) (decided in explore).
- **A2** No UI; terminal text only (affects all criteria) (decided in explore).
- **A3** The view reads the last cycle's recorded decisions and makes no GitHub read and no model call; before any cycle the queue section reads `queue: no cycle yet (cplat dispatch plan shows the candidates)` (other option: evaluate afresh on each call as `plan` does; affects AC-272.4, AC-272.5, AC-272.8).
- **A4** The queue holds every item that starts without a person acting once its reason clears: ready items, items under a line limit, `ship-busy` and `ship_slots`, `overlaps`, `blocked`, `filler only`; `held` keeps `skipped`, `claimed`, `duplicate`, `needs-spec` and caller holds; `needs-decision`, `stuck` and `needs-approval` move to `needs you` (other option: keep `blocked` and line-limited items under `held` as today; affects AC-272.4, AC-272.5, AC-272.7).
- **A5** "Waiting for another spec" is the existing `blocked` rule (`blocked by #N` or `depends on #N` with #N open), shown as `blocked (#<n> is open)` in its priority place in the queue (other option: a separate dependency field on specs; affects AC-272.5).
- **A6** A start hold of the whole line is printed once with the gate's existing text on the `starts:` header line, and queued items show only its short name, so AC-210.6 to AC-210.8 keep their `held: …` texts in `status` without repeating them per item (other option: the full gate text on every queued line; affects AC-272.1, AC-272.5).
- **A7** `--watch` without a terminal, or with `--json`, refuses with exit 2 instead of printing once, so a script never mistakes it for a one-shot status (other option: print the view once and exit 0; affects AC-272.8).
- **A8** On a terminal only the name column is shortened, to no fewer than 12 characters; piped output is never shortened, so it stays searchable (other option: always fit 120 columns; affects AC-272.2).
- **A9** A remote claim is a row of the slot table with slot `remote`, and AC-265.1's `remote: …` line stays below the table unchanged (other option: supersede AC-265.1's status clause and drop the line; affects AC-272.2, AC-272.10).
- **A10** The text table drops the unit id, mode, pid and log path to keep rows readable; `--json` keeps them, and a quiet row prints its log path below it (other option: keep them as columns; affects AC-272.2, AC-272.3).
- **A11** Last activity is the newest of a log write, a commit on the unit's branch and a phase or task change; 30 minutes without it marks the row quiet; paused units, remote rows and units inside a recorded wait are exempt (other option: log writes only; affects AC-272.3).
- **A12** "`plan` keeps only the policy and pacing detail" is read as: the view does not repeat the policy and pacing detail, and `plan`'s output stays as AC-210.2 defines it, candidate list included (other option: drop the candidate list from `plan`'s text, superseding part of AC-210.2; affects AC-272.10).
- **A13** `needs you` lists the kinds of `cplat dispatch inbox` plus `hold` (spec 264); the watchdog kinds of spec 271 stay on its `watchdog:` line (other option: list them under `needs you` too; affects AC-272.7).
- **A14** The `today` line counts units delivered and escalated since local midnight and carries today's tokens of the limit; the plan usage and cost lines stay in the header (other option: a separate tokens line as today; affects AC-272.1).
- Decided by the user (2026-12-26, stop of spec-272.1): red-tests: wrong failures after 2 tester rounds: 8 tests in test_272_status_view.py error (ValueError: not enough values to unpack; KeyError idle/starts) instead of failing on missing behaviour (see log 20261224-113714-test-fast-red.log) Answer: "One more tester round, only for tests/cplat/test_272_status_view.py and tests/cplat/support_272.py. The 8 tests error in their own helper (ValueError: not enough values to unpack; KeyError idle/starts). Every helper that splits a line or reads a key must return an empty value no assertion accepts when the new output is missing, as support_272.Missing already does for JSON, so each test fails on its assertion. Change no criterion and drop no assertion. The tests aren't frozen yet."

## Notes for the architect

- The waits-for reason and the processing order come from the same code that schedules, so the view cannot drift from what the dispatcher does.
- Today a start hold turns every ready item into `held: budget` in the cycle record, and only ready items without a slot reach `queue`; the record needs the reason per item so that `queue` and `held` in `--json` keep their old meaning while `waiting` carries the new list.
- The text of `status` is not part of spec 263's promise, but tests pin it (for example the module tests of the status view assert `#4  fix  single` and `#5  blocked (#1 is open)`); those assertions change with this spec. The dispatch guide's status description and the public JSON page change too.
- Spec 270 (`ship_slots`, `overlaps`) and spec 265 (remote claims) may not be built yet; their reasons and rows appear once they exist.

## Open questions

None.

<!-- Priority levels (spec 196) for the product-manager's PRIORITY line: P0 an outage, data loss, a security problem, or something that blocks all other work; P1 a normal bug or feature; the fallback when nothing signals urgency; P2 cosmetic, a convenience, or something with an easy workaround. A reason is "P<n>: <phrase>", one of: P0: outage, data loss, security problem, blocks all other work; P1: normal bug or feature; P2: cosmetic, convenience, easy workaround. -->

## Changelog

- 2026-12-22 created
- 2026-12-22 priority P1 proposed: P1: normal bug or feature
- 2026-12-22 amended (answers): tracks no issue; `plan` stays unchanged (A12) and blocked items join the queue (A4)
- 2026-12-22 approved
- 2026-12-24 building
- 2026-12-26 answer to the stop of spec-272.1 approved by the user: "One more tester round, only for tests/cplat/test_272_status_view.py and tests/cplat/support_272.py. The 8 tests error in their own helper (ValueError: not enough values to unpack; KeyError idle/starts). Every helper that splits a line or reads a key must return an empty value no assertion accepts when the new output is missing, as support_272.Missing already does for JSON, so each test fails on its assertion. Change no criterion and drop no assertion. The tests aren't frozen yet."
- 2026-12-29 draft: amend: an old reading without a calibration lets one unit run instead of holding every start for good (AC-272.11, #1795)
- 2026-12-29 approved
- 2026-12-29 done
