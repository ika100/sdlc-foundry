# Design — 272 The dispatcher status shows slots, queue order and why

## Decisions

- **The scheduler records the reason; the view only reads it.** `dispatch_cycle._schedule` sets one waits-for reason on each
  entry at the point where it decides to skip it (`Entry.wait`), and `run_cycle` records the queued entries as
  `last_cycle.waiting` in `state.json`. `status` (and `--watch`) render that record and never evaluate candidates themselves.
  Then `plan` and the view cannot drift apart: both come from the same `_schedule` pass (AC-272.5, A3). This extends spec 167's
  existing pattern (`status` already reads `last_cycle.queue`/`held`), so no ADR.
- **Reason order is the order of the code**, with the start hold first, because the gate is the first decision of a cycle
  (`gate()` runs before `_judge`): start hold (incl. paused/draining) → judge holds (`blocked`, `overlaps`, `filler only` from
  `dispatch_filler.split`) → ship busy / ship_slots → no free slot (first reading, pace band, no free slot) → checks fallback.
  A blocked item therefore reads `blocked (#1 is open)`, not `no free slot`, even when the slots are full.
- **Queue order without changing the schedule.** The ready entries keep exactly their `_schedule` order (pins, `priority`); the
  queued entries the judge held (`blocked`, later `overlaps`) are placed where `dispatch_ready.order` puts them among the whole
  group, and the scheduled entries refill the other positions in their schedule order. A plain re-sort of the union could
  swap two ready items under `spec-order`, which would break "the order of the items `plan` lists as ready is the same" (AC-272.4).
  Filler-only items form a second group after every regular item.
- **`queue` and `held` of `--json` keep their meaning bit for bit**: `run_cycle` still computes them as today; `waiting` is a new
  key beside them in the record (spec note 2).
- **`status` drops spec 262's pre-cycle `evaluate()` call.** It read GitHub and ran the judge outside a cycle; A3 and AC-272.8 forbid
  both. Before the first cycle the view prints `queue: no cycle yet (cplat dispatch plan shows the candidates)` and `held` in
  `--json` is the (empty) record, which is its documented meaning ("the items the last cycle held back"). AC-272.11 replaces the
  AC-262.8 status clause that relied on it.
- **`needs you` comes from the cycle record plus local files.** The cycle already reads the repo inbox for its notification pass
  (`dispatch_notify.inbox` → `needs.collect_repo`, a GitHub read); `run_cycle` reads it once, passes it to `notify_pass` and records
  a compact copy as `last_cycle.needs`. The view merges it with what is local and fresher: `needs.json` (`budget`, `stuck`) and the
  caller holds (`dispatch_hold.items`), which replace the recorded items of those three kinds. Held items with `needs-decision`,
  `stuck` or `needs-approval` that no need covers get a line built from the hold (AC-272.7).
- **Pace band before first reading in the idle line, literally as AC-272.1 orders it.** In first-reading mode the band is 1
  (`max_running = 1`), so the idle line reads `pace band (at most 1 running)` and the header's plan line already reads
  `plan usage unknown: 1 unit until the first reading` (AC-272.11). Queued items follow AC-272.5's order, where `first reading`
  comes before `pace band`, so they read `waits for: first reading`. The idle text `plan usage unknown: 1 unit until the first
  reading` is kept in the order but is only reached if a future pace sets `first_reading` without a band.
- **An old reading without a calibration opens one unit, like no reading** (AC-272.11 as amended 2026-12-29, #1795). `pace()` sets
  `new_reading` when both windows have a reading and at least one of them is stale without a calibration; the hold
  `plan usage unknown` is gone, because nothing but a unit's own run brings a new reading on an unattended machine. The old value
  stays a floor: `_hold` compares `used`, else the last value (0 after its window's reset), with the same limits, so a
  reading of 85 % keeps `plan-window 85 % ≥ 80 %` until the reset. `used` in the JSON stays null and `source` stays `unknown`,
  since the floor is no reading of now. `first_reading` keeps its meaning (public JSON); `plan.new_reading` is a new key.
- **Header order with the lines other specs pin.** AC-198.9 pins `release hold:` as the second line; it stays there, so the
  AC-272.1 header lines keep their relative order with it in between. Warnings and hints (AC-210.4, AC-210.10) move from the
  header to the tail, so `starts:` directly follows the plan/cost lines.
- **The view writes nothing on `--watch`.** `--watch` skips `_expire_and_publish` (it ends leases and notifies), asks the gate with
  `with_needs=False` (the gate's need list writes `budget_since`) and reads wait marks with `waits.live(..., prune=False)`. Plain
  `status` keeps its lease expiry as today (AC-265.8).
- **Remote rows on the JSON page.** `slots.remote[]` gains `title` (listed). Its `tasks`, `last_activity` and `quiet_minutes` are
  always null (a remote slot reports none of them), and the contract test of spec 263 requires every listed row to be non-null in
  some fixture, so the page names these three keys in the prose of the section instead of as rows. This is the one place the page
  cannot list an added key as AC-272.9 asks; the keys are emitted with null as stated.
- **Activity without a heartbeat.** "A change of its phase or task" is read from the modification time of the unit's
  `cplat-ship.json` and `cplat-units.json` in its git dir (both written exactly when the phase or a task's state changes), the commit
  from `git log -1 --format=%ct` in the unit's worktree, the log from its file's modification time. The unit file is not used: the
  loop rewrites it for its own bookkeeping.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_waiting.py` | `Wait`, the reason table, `line(why_not, text)`, `no_slot(gate, total, room)`, `ship_busy(item)`, `held(verdict)`, `fallback(entry, free_left)`, `queue(entries, priority, pins)`, `doc(entry, position)`, `idle(...)` | new |
| `scripts/cplat/dispatch_activity.py` | per-unit facts from local files: `title`, `tasks`, `last_activity`, `quiet_minutes`, `wait` | new |
| `scripts/cplat/dispatch_cycle.py` | `Entry.wait`, the reason at each decision of `_schedule`/`_fill`, `last_cycle.waiting`/`titles`/`needs` | changed |
| `scripts/cplat/dispatch_units.py` | `start` writes `title` into the unit file | changed |
| `scripts/cplat/waits.py` | `live(repo, session=None, *, prune=True)` | changed |
| `scripts/cplat/dispatch_gate.py` | `gate(..., with_needs=True)` | changed |
| `scripts/cplat/dispatch_view.py` | `status_doc(repo, slug, policy, gate=None, *, readonly=False)` with the new keys; `render_status` delegates | changed |
| `scripts/cplat/dispatch_status_text.py` | the text: header, slot table fitted to a width, queue, needs you, held, tail, today | new |
| `scripts/cplat/dispatch.py` | `status --all`, `status --watch` | changed |

## Contract

### Command line

`cplat dispatch status [--json] [--all] [--watch] [--repo DIR]`

| Call | Result |
|---|---|
| `status` | the view, exit 0; the queue section shows at most 10 lines, then `  +<k> more (cplat dispatch status --all)` |
| `status --all` | the view with every queued item, no `more` line |
| `status --json` | the document below (`waiting` always holds every queued item, `--all` or not) |
| `status --watch` (stdout is a terminal) | clear screen (`\x1b[H\x1b[2J`), line `every 30 s · updated HH:MM:SS · Ctrl-C to stop`, one empty line, the view; again every 30 s; Ctrl-C prints nothing more and exits 0 |
| `status --watch --json` | stderr `ERROR: --watch cannot be combined with --json`, exit 2, nothing on stdout (checked first) |
| `status --watch`, stdout not a terminal | stderr `ERROR: --watch needs a terminal (use cplat dispatch status or --json)`, exit 2, nothing on stdout |

The `ERROR: ` prefix is the one every refusal of `cplat dispatch` prints (`ds.ItemRefused`, exit 2). `--watch` with `--all`
shows every queued item. A redraw reads only local files (state, unit files, needs.json, git dirs, `git log` in the unit
worktrees); it writes no file, starts no model call and runs no `gh`. Seams for tests: `dispatch.sleep`, `dispatch.isatty`
(default `sys.stdout.isatty`), `dispatch.WATCH_EVERY = 30.0`, `dispatch_status_text.width()` (terminal columns, None when
stdout is not a terminal).

### The view (text)

Lines in this order; `[...]` only where it applies. Times are local `HH:MM`. Cells of the slot table are left-aligned, padded to
the widest cell of their column and separated by two spaces; no cell contains two spaces in a row, so `re.split(r"\s{2,}", row)`
yields the cells (`last activity` is one head).

```
dispatcher: running (pid 4321)  [pause]                 # or `dispatcher: not running`; `  [drain]`
[release hold: 6.1.0 since 2026-11-10 10:20]            # AC-198.9: stays the second line
plan usage: ... | cost today: ...                       # as today (_budget_lines without warnings and hints)
starts: allowed | starts: held: <gate text> | starts: paused | starts: draining
slots: 1 of 4 in use                                    # as today (_slots_line)
[idle: 3 of 4 slots free: pace band (at most 1 running)]    # only with a free slot
[slot    item     name            kind  phase  tasks  since  tokens  last activity  pr]
[1       #12      Fix the parser  fix   running  -    09:05  1,500   09:41          #9]
[2       spec-007 Price alerts    ship  build  2/5    08:10  ?       quiet 31 min   -]
[    log: /path/to/spec-007.1.log]                      # only under a quiet row
[remote  #42      Retry mails     fix   claimed  -    10:00  -       lease until 16:00  -]
[  remote: c1 #42 (lease until 16:00)]                  # AC-265.1, unchanged
[  lease expired: c3]
[  held by <command> (manual)  pid ...]                 # AC-184, unchanged
queue (12):                                             # or `queue: no cycle yet (cplat dispatch plan shows the candidates)`
1. #14  fix  Crash on empty cart  waits for: pace band (at most 1 running)
2. #5  fix  Retry the export  waits for: blocked (#1 is open)  roadmap: now (build-now)
...
  +2 more (cplat dispatch status --all)
needs you (2):                                          # or `needs you: nothing`
  spec-009  approve  since 08:30  draft without open questions  → /component:spec approve 9
  #1  hold  since 10:02  waiting for the vendor fix  → cplat dispatch hold issue-1 --clear
held (1):
  #8  Old duplicate  held: duplicate (PR #77)
  #1  Mail retries  held: waiting for the vendor fix    # a caller hold: `held: <the caller's reason>` (AC-264.2)
escalated today (1):                                    # as today
  issue-3.1  #3  escalated: looping  looping: ...
[warnings, then hints]                                  # as today, moved here
[usage unknown: issue-2.1]
last cycle: 2026-11-10T11:59:00
[platform line]
today (2026-11-10): delivered 3 · escalated 1 · tokens 1,234,567 of 20,000,000 (raised for today)
```

- **Slot table** (AC-272.2): shown when `slots.units` or `slots.remote` has a row; one row per local unit in slot order, then one
  per remote claim. `item` as in the unit (`#<n>` or `spec-<NNN>`); `name` the title (`-` when unknown); `kind` `fix`/`ship`;
  `phase` as today, a paused unit `paused (phase <p>, checkpoint <7 chars or ->)`; `tasks` `<done>/<total>` or `-`; `since` the
  start `HH:MM`; `tokens` with thousands separators or `?`; `last activity` `HH:MM`, `quiet <m> min` or `waiting: <command>`
  (`--:--` when nothing is known); `pr` `#<number>` from the pull request URL or `-`. A remote row: slot `remote`, phase `claimed`,
  since the claim time, `-` for tasks, tokens and pr, last activity `lease until HH:MM`; a landing claim shows phase `landing`.
- **Fitting** (A8): `width()` is None off a terminal: nothing is shortened. On a terminal narrower than a row, the name column
  shrinks to `max(12, widest_name - (row_width - width))` and longer names end in `…` (the cut name plus `…` has exactly the
  column width). No other cell changes; a row may stay wider than the terminal when 12 is reached.
- **Quiet** (AC-272.3): `quiet_minutes >= 30` → `quiet <m> min` and the next line `    log: <log path>`. Never for a paused unit,
  a remote row, or a unit with a live wait mark in its worktree (`waits.live(worktree, prune=False)` non-empty), whose cell is
  `waiting: <first command>`. No need, no notification.
- **Queue line** (AC-272.4/5): `<pos>. <item>  <kind>  <title or ->  waits for: <text>`, then `  roadmap: <tag>` when the item
  has one (spec 245). Up to 10 lines without `--all` (AC-272.6).
- **Needs-you line** (AC-272.7): `  <item>  <kind>  since HH:MM  <reason on one line>  → <command>`; `item` is `#<issue>`,
  `spec-<NNN>` from the need's spec, or `-` (a `budget` need); sorted by `since`.
- **Held line** (AC-272.7): every `last_cycle.held` entry whose reason is not queued (see the table) and not
  `needs-decision`/`stuck`/`needs-approval`: `  <item>  <title or ->  held: <reason>` plus ` (<detail>)` when there is one; for
  reason `hold` it is `held: <the caller's reason>`; `skipped` reads `held: skipped (<reason>)`.
- **Idle line** (AC-272.1): `idle: <free> of <total> slots free: <text>`, `free` as `slots_doc` counts it. Text: the first of
  `paused`, `draining`, the start hold's waits-for text (`5-hour stop`, …), `pace band (at most <m> running)` (the gate's
  `max_running` is set and below `total`), `plan usage unknown: 1 unit until the first reading` (`first_reading`, no band),
  `ship_slots reached (<k> of <N>)` (a recorded `ship-slots` wait), `every ready item overlaps running work` (every recorded
  wait of a ready item is `overlaps`), `nothing ready`.
- **Today line** (AC-272.1, A14): `delivered` = history entries with outcome `done` ended today; `escalated` = the rows of
  `escalated today`; tokens and limit as the former `tokens today` line (`no limit set` in place of `<limit>`, ` (raised for
  today)` appended). It is the last line.

### Waits-for reasons (AC-272.5)

`Wait(group, reason, text)`; `reason` is the key in `--json`, `text` what the view prints.

| group | reason | text | set when |
|---|---|---|---|
| `line` | `pace` | `pace` | start hold `ahead of weekly pace` |
| `line` | `weekly-target` | `weekly target` | start hold `weekly target reached` |
| `line` | `5-hour-stop` | `5-hour stop` | start hold `plan window` |
| `line` | `usage-limit` | `usage limit until HH:MM` (the gate text) | start hold `usage limit` (plan pace or remote slot) |
| `line` | `daily-budget` | `daily budget` | start hold `daily budget reached` (USD or tokens) |
| `line` | `monthly-budget` | `monthly budget` | start hold `monthly budget reached` |
| `line` | `usage-unknown` | `usage unknown` | start hold `usage unknown` or `plan usage unknown` |
| `line` | `first-reading` | `first reading` | no free slot while `gate.first_reading` |
| `line` | `new-reading` | `new reading` | no free slot while `gate.new_reading` |
| `line` | `pace-band` | `pace band (at most <m> running)` | no free slot, `gate.max_running < total` and fewer than `total` slots occupied |
| `line` | `paused` | `paused` | the pass is paused (steering or #858 mid-pass) |
| `line` | `draining` | `draining` | the pass drains |
| `slots` | `no-free-slot` | `no free slot` | no free slot otherwise |
| `slots` | `ship-busy` | `ship slot busy (<item>)` | a ship unit runs (`<item>` of that unit) or an earlier ship candidate took the slot |
| `slots` | `ship-slots` | `ship_slots reached (<k> of <N>)` | a verdict with reason `ship-slots` (spec 270, once built) |
| `other-work` | `overlaps` | `overlaps (<detail>)` | a verdict with reason `overlaps` (spec 270, once built) |
| `other-work` | `blocked` | `blocked (#<n> is open)` | a verdict with reason `blocked` |
| `checks` | `premise` | `premise not yet checked` | a ready fix left without a premise verdict while a slot was still free (start error, `limit` reached) |
| `checks` | `filler-only` | `filler only` | `hold_filler`, or a filler entry not tried because regular items are ready |

The start hold (`sched.why_not` at that moment) is checked first at every entry, so it also applies to judge-held queued items.
The fallback for a ship entry left ready with a free slot is `no-free-slot`. Queued = not started, not closed, and the verdict is
`ready` or held with `budget`, `ship-busy`, `ship-slots`, `overlaps`, `blocked` or `filler only` (A4). Everything else held
stays in `held`.

### `last_cycle` record (internal, `state.json`)

Added beside the unchanged `at`, `read_at`, `queue`, `held`, `slots`:

```
"waiting": [{"item": "#14", "key": "issue-14", "kind": "fix", "title": "Crash on empty cart", "mode": "single",
             "waits_for": {"group": "line", "reason": "pace-band", "text": "pace band (at most 1 running)"},
             "roadmap": "now (build-now)"?}],          # in queue order
"titles": {"#14": "Crash on empty cart", ...},          # every candidate of the pass
"needs":  [{"item": "spec-009", "kind": "approve", "since": "2026-11-10T07:30:00Z", "reason": "...", "command": "..."}]
```

`needs` holds the inbox items of the seven `dispatch.INBOX_KINDS`; when the inbox read raises, the previous `needs` is kept.

### `status --json` (schema 1, added keys only; AC-272.9)

| Field | Type | Null | Meaning |
|---|---|---|---|
| `starts` | object | no | Whether a cycle may start units now (the gate, as in `plan`). |
| `starts.allowed` | boolean | no | True when nothing holds starts. |
| `starts.why_not` | string | yes | The gate's key (`paused`, `drain`, `plan window`, …), null when allowed. |
| `starts.text` | string | yes | The gate's text, null when allowed. |
| `idle` | object | yes | Why slots stay free; null when no slot is free. |
| `idle.free` / `idle.total` | integer | no | Free slots, all slots. |
| `idle.reason` | string | no | `paused`, `draining`, `start-hold`, `pace-band`, `first-reading`, `ship-slots`, `overlaps`, `nothing-ready`. |
| `idle.text` | string | no | The text after `slots free: `. |
| `waiting` | array | no | Every queued item of the last cycle, in queue order (empty before the first cycle). |
| `waiting[].position` | integer | no | 1-based place. |
| `waiting[].item` / `kind` / `title` | string | no | As in the view (`title` may be empty). |
| `waiting[].waits_for` | object | no | `group` (`line`/`slots`/`other-work`/`checks`), `reason`, `text` (strings, table above). |
| `waiting[].roadmap` | string | absent | The roadmap tag, when the item has one. |
| `needs_you` | array | no | The `needs you` lines: `item`, `kind`, `since` (string), `reason`, `command`. |
| `today` | object | no | `delivered`, `escalated` (integers, since local midnight). |
| `slots.units[].title` | string | yes | The issue or spec title, null when unknown. |
| `slots.units[].tasks` | object | yes | `{done, total}` (integers) of the unit's plan tasks, null without a plan. |
| `slots.units[].last_activity` | string | yes | Local ISO time of the newest log write, commit, phase or task change; null when none is known. |
| `slots.units[].quiet_minutes` | integer | yes | Minutes without activity when 30 or more and the unit can be quiet; else null. |
| `slots.units[].wait` | string | yes | The command of a running recorded wait in the unit's worktree, else null. |
| `slots.remote[].title` | string | yes | The title of the claimed item, null when unknown. |

`slots.remote[]` also carries `tasks`, `last_activity`, `quiet_minutes`, always null (named in the page's prose, see Decisions).
Every key the document had keeps its meaning; `queue` and `held` are computed as before.

### Unit facts (`dispatch_activity`)

```
title(unit, titles) -> str | None          # unit["title"] (written by start), else titles[unit["item"]]
tasks(worktree) -> {"done": int, "total": int} | None
    # ids of the units file rows whose id starts with "task:" or "batch:" (split on ","); done = ids of rows with status done
last_activity(unit) -> datetime | None     # max(mtime(log), commit time of HEAD in worktree, mtime(<git dir>/cplat-ship.json),
                                           #     mtime(<git dir>/cplat-units.json)); a missing source is skipped
wait(worktree) -> str | None               # waits.live(Path(worktree), prune=False)[0] or None
quiet_minutes(unit, phase, now) -> int | None   # None when phase is paused or wait() is set; else minutes >= 30 or None
```

## Data

`state.json` `last_cycle` gains `waiting`, `titles`, `needs` (above); the unit file gains `title`. Units started before the release
have no `title`; the view falls back to `last_cycle.titles`, then `-`. No migration.
