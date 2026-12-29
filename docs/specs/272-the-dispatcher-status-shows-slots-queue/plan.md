---
spec_id: 272-the-dispatcher-status-shows-slots-queue
shape: platform
spec_hash: 8a878f9b5ae9
summary: The cycle records one waits-for reason per queued item, the queue in processing order and the inbox needs; cplat dispatch status renders a header with starts and idle lines, a fitted slot table with last activity and quiet marks, one ordered queue with reasons, needs you and held sections and a today line, adds --all and --watch, and status --json gains starts, idle, waiting, needs_you, today and per-unit facts
tasks:
  - id: t8
    title: An old reading without a calibration opens one unit (dispatch_pace)
    files: [scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, tests/cplat/test_210_pace_module.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py]
    covers: [AC-272.11]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t1
    title: Waits-for reasons, queue order and idle reason (dispatch_waiting)
    files: [scripts/cplat/dispatch_waiting.py, tests/cplat/test_dispatch_waiting.py]
    covers: [AC-272.4, AC-272.5]
    parallel_safe: true
    depends_on: [t8]
    done: true
  - id: t2
    title: Unit facts from local files and the unit title at start
    files: [scripts/cplat/dispatch_activity.py, scripts/cplat/waits.py, scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_activity.py]
    covers: [AC-272.2, AC-272.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: The cycle sets a reason per entry and records waiting, titles and needs
    files: [scripts/cplat/dispatch_cycle.py, tests/cplat/test_dispatch_cycle_waiting.py]
    covers: [AC-272.4, AC-272.5, AC-272.7, AC-272.10, AC-272.11]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: status_doc gains starts, idle, waiting, needs_you, today and unit facts, read-only
    files: [scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_gate.py, tests/cplat/test_dispatch_status_doc.py, tests/cplat/test_262_plan.py]
    covers: [AC-272.1, AC-272.3, AC-272.7, AC-272.9, AC-272.11]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t5
    title: The status text (header, fitted slot table, queue, needs you, held, today)
    files: [scripts/cplat/dispatch_status_text.py, scripts/cplat/dispatch_view.py, tests/cplat/test_dispatch_status_text.py, tests/cplat/test_dispatch_view.py, tests/cplat/test_167_steering.py, tests/cplat/test_264_caller_hold_dispatch.py]
    covers: [AC-272.1, AC-272.2, AC-272.3, AC-272.4, AC-272.5, AC-272.6, AC-272.7, AC-272.10, AC-272.11]
    parallel_safe: true
    depends_on: [t4]
    done: true
  - id: t6
    title: cplat dispatch status --all and --watch
    files: [scripts/cplat/dispatch.py, tests/cplat/test_dispatch_watch.py]
    covers: [AC-272.6, AC-272.8]
    parallel_safe: true
    depends_on: [t5]
    done: true
  - id: t7
    title: Public JSON page, fixtures, dispatcher guide and changelog fragment
    files: [docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, docs/dispatch.md, docs/changelog.d/272-status-slots-queue-why.added.md]
    covers: [AC-272.9, AC-272.10]
    parallel_safe: true
    depends_on: [t4]
    done: true
---

## t8 — An old reading without a calibration opens one unit (dispatch_pace)

**Files:** scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, tests/cplat/test_210_pace_module.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py
**Covers:** AC-272.11
**Goal:** the pace of design.md "An old reading without a calibration opens one unit": a dispatcher whose only readings come from
its own units never stands still for good.

**Implementation notes:**
- `Window` gains an internal `floor: float | None = None` (the last value, 0 after the reset), set by `_window` only when `used` is
  None and a reading exists. `_hold` compares `used`, else `floor`; a window with neither is skipped, and the
  `plan usage unknown` hold goes. `doc()` never shows the floor.
- `Pace.new_reading`: no hold, not `first_reading`, and a window has a reading but no `used`. Then `max_running = 1`,
  `filler = False`, `source = "unknown"`, `origin = None`. With a hold from a floor: `new_reading` False, `source = "unknown"`.
- `doc()` gains `new_reading`; `Gate.new_reading` and `NEW_READING_TEXT = "plan usage unknown: 1 unit until the new reading"`,
  `NEW_READING_HELD = "plan usage unknown (waiting for the new reading)"` beside the first-reading ones; `_schedule` and
  `plan_line` use them exactly where they use the first-reading texts.
- `docs/JSON-OUTPUTS.md`: a row `plan.new_reading` beside each `plan.first_reading` row, with its fixture.
- `tests/cplat/test_210_pace_module.py`: the unit test that expects the hold for a stale reading without a calibration expects
  `new_reading` and no hold; add the floor cases (at the stop, after the reset, ahead of the weekly pace).

**Done when:** `test_272_old_reading.py` (all but the queue lines of its first test, which t3 to t5 build), `test_210_*`, `test_262_*`, `test_263_*` and the JSON page's contract test pass.

## t1 — Waits-for reasons, queue order and idle reason (dispatch_waiting)

**Files:** scripts/cplat/dispatch_waiting.py, tests/cplat/test_dispatch_waiting.py
**Covers:** AC-272.4, AC-272.5
**Goal:** one pure module that owns the reason table of design.md "Waits-for reasons", the queue order and the idle reason, so the
cycle (t3) and the view (t4) share it and nothing else spells a reason.

**Implementation notes:**
- `@dataclass(frozen=True) class Wait: group: str; reason: str; text: str` plus `as_dict()`.
- `line(why_not, text) -> Wait`: map the gate keys (`dispatch_gate.PAUSED`, `DRAIN`, `DAILY`, `MONTHLY`, `UNKNOWN`, and the pace
  keys `ahead of weekly pace`, `weekly target reached`, `plan window`, `usage limit`, `plan usage unknown`) exactly as the table;
  `usage limit` keeps the gate text as its text.
- `no_slot(gate, total, room) -> Wait`: `first-reading` when `gate.first_reading`; `new-reading` when `gate.new_reading`; `pace-band` when `gate.max_running` is set,
  below `total` and `room > 0`; else `no-free-slot`.
- `ship_busy(item)`, `held(verdict) -> Wait | None` (blocked, overlaps, ship-slots, filler only; None for a reason that is not
  queued), `fallback(kind) -> Wait` (fix: `premise`, ship: `no-free-slot`), `QUEUED = {"budget", "ship-busy", "ship-slots",
  "overlaps", "blocked", "filler only"}`, `queued(entry) -> bool`.
- `queue(entries, priority, pins) -> list` (entries need `.v`, `.started`, `.closed`, `.filler`, `.scheduled`): two groups, regular
  then filler-only (`e.filler` or reason `filler only`); in each group compute `dispatch_ready.order([e.v ...], priority, pins)`,
  keep judge-held entries at their place and refill the places of `scheduled` entries with those entries in their given order
  (design.md Decisions). Map verdicts back by identity.
- `doc(entry, position) -> dict` (the `last_cycle.waiting` row of design.md, `roadmap` only when the candidate has one).
- `idle(free, total, paused, gate, waiting) -> dict | None` with `reason`/`text` in the design's order (`paused` is the steering
  value `pause`/`drain`).
- Unit tests: every table row, the spec-order case where a re-sort would swap two ready items, pins first, filler group last,
  each idle reason including pace band winning over first reading.

**Done when:** `tests/cplat/test_dispatch_waiting.py` passes and the module imports nothing from `dispatch_cycle` or
`dispatch_view`.

## t2 — Unit facts from local files and the unit title at start

**Files:** scripts/cplat/dispatch_activity.py, scripts/cplat/waits.py, scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_activity.py
**Covers:** AC-272.2, AC-272.3
**Goal:** the per-unit facts the slot table shows (title, tasks, last activity, quiet, recorded wait), read from local files only.

**Implementation notes:**
- `dispatch_activity.title/tasks/last_activity/wait/quiet_minutes` as design.md "Unit facts"; `QUIET_MINUTES = 30`; the clock is
  `dispatch_state.now()`.
- `tasks` reads `units.rows(Path(worktree))` (broken file → None, as `_paused_at` does); only `task:`/`batch:` ids count.
- `last_activity`: `os.stat().st_mtime` of the log and of `<git dir>/cplat-ship.json` and `cplat-units.json` (`core.git_dir`),
  the commit time from `git -C <worktree> log -1 --format=%ct` (`core.run`, `check=False`, short timeout); any failing source is
  skipped; returns a naive local datetime.
- `waits.live(repo, session=None, *, prune=True)`: with `prune=False` dead marks are skipped but not removed. Existing callers
  keep the default.
- `dispatch_units.start` adds `"title": cand.title` to the unit dict; nothing else in that module changes.
- Unit tests: a 31-minute-old log gives 31, 29 gives None, a paused phase and a live wait mark give None, a newer commit or units
  file resets the age, tasks counting with batch ids, `prune=False` leaves a dead mark on disk.

**Done when:** `tests/cplat/test_dispatch_activity.py` and the existing `waits` and `dispatch_units` tests pass.

## t3 — The cycle sets a reason per entry and records waiting, titles and needs

**Files:** scripts/cplat/dispatch_cycle.py, tests/cplat/test_dispatch_cycle_waiting.py
**Covers:** AC-272.4, AC-272.5, AC-272.7, AC-272.10, AC-272.11
**Goal:** `_schedule` and `_fill` record why each entry did not start, and `run_cycle` writes the queue in processing order,
the titles and the inbox needs into `last_cycle`, without changing a single scheduling decision or the `plan` document.

**Implementation notes:**
- `Entry` gains `wait: dispatch_waiting.Wait | None = None` and `scheduled: bool = False` (True for entries made from `ordered`).
- In `_schedule`, at every `continue` that leaves an entry unstarted, set `e.wait`: the start hold (`sched.why_not` at that
  moment, paused and drain included) first, then ship busy (`ds.item_of(ds.unit_key(ship_unit))` or `ship_taken`), then
  `no_slot(gate, total, len(free_numbers(running, total)))`; start errors and the `limit` cut use `fallback`; the #858 mid-pass
  pause gives `paused`. Filler entries appended untried: start hold, else `filler-only`. `_fill`: ship busy / no slot / paused.
- Judge-held entries appended at the end: start hold if `sched.why_not`, else `dispatch_waiting.held(v)`.
- `run_cycle`: `out.waiting = [doc(e, i) for i, e in enumerate(queue(sched.entries, policy.values["priority"], pins), 1)]`;
  `titles` from every entry's candidate; `_record` writes both next to the unchanged `queue`/`held`.
- After `write_needs`, read `doc = dispatch_notify.inbox(repo)` once inside the existing try, pass it to `notify_pass(repo, slug,
  doc)`, and record `last_cycle.needs` (item, kind, since, reason, command; item from `object.issue` → `#<n>`, `object.spec` →
  `spec-<NNN>`, else `-`); on an exception keep the previous `needs`.
- `_candidate_doc`, `evaluate`, `preview` and `CycleResult.queue/held` stay byte-identical (AC-272.10 guard).
- Unit tests: a start hold, first reading with 3 ready fixes (one starts, two `first-reading`, AC-272.11), ship busy, blocked in
  its priority place, a pinned item first, filler-only last, `plan --json` unchanged for the same world, `needs` recorded and
  kept when the inbox raises.

**Done when:** `tests/cplat/test_dispatch_cycle_waiting.py` and every existing `test_167_*`, `test_210_*`, `test_262_*`,
`test_265_*` and `test_dispatch_cycle*` test pass.

## t4 — status_doc gains starts, idle, waiting, needs_you, today and unit facts, read-only

**Files:** scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_gate.py, tests/cplat/test_dispatch_status_doc.py, tests/cplat/test_262_plan.py
**Covers:** AC-272.1, AC-272.3, AC-272.7, AC-272.9, AC-272.11
**Goal:** the `status --json` document of design.md "status --json", built from the record and local files, with no GitHub read
and, with `readonly=True`, no write.

**Implementation notes:**
- `dispatch_gate.gate(..., with_needs: bool = True)`: with False `needs` stays empty and `db._since` is not called.
- `status_doc(repo, slug, policy, gate=None, *, readonly=False)`: the gate with `with_needs=False` (status never used its needs);
  remove the `g.first_reading` branch that called `dispatch_cycle.evaluate` (design.md Decisions).
- Add `starts` (`starts_doc`), `idle` (`dispatch_waiting.idle` with `slots_doc(...)["free"]`), `waiting` (record rows plus
  `position`, `[]` without a record), `needs_you`, `today`; per unit row `title`, `tasks`, `last_activity` (ISO, seconds),
  `quiet_minutes`, `wait`; per remote row `title` and null `tasks`/`last_activity`/`quiet_minutes`.
- `needs_you`: `last_cycle.needs` minus kinds `budget`/`stuck`/`hold`, plus `needs.json` items (`ds.needs_path`) and
  `dispatch_hold.items(slug)` mapped the same way, plus one line per held entry with `needs-decision` (kind `answer`, command
  `cplat dispatch answer <item> --answer "<text>"`), `stuck` (kind `stuck`, `cplat dispatch resume <item>`) or `needs-approval`
  (kind `approve`, `/component:spec approve <n>`) whose item has no need yet, `since` = `last_cycle.at`; sorted by `since`.
- Keep a top-level `last_cycle` key as the time string; expose the record under a private name only if needed (not in JSON).
- `tests/cplat/test_262_plan.py`: the status half of the first-reading test now runs a cycle first and asserts
  `waiting[].waits_for.reason == "first-reading"` for the two waiting fixes; its `plan` assertions stay (AC-272.11 replaces the
  status clause of AC-262.8).
- Unit tests: every new key with and without a record, `idle` null with no free slot, needs merge and de-duplication, a
  file fingerprint of the state dir unchanged by `status_doc(..., readonly=True)`.

**Done when:** `tests/cplat/test_dispatch_status_doc.py`, `tests/cplat/test_262_plan.py` and the existing `test_dispatch_view*`,
`test_198_hold_cmd.py`, `test_210_pace.py` and `test_265_*` tests pass.

## t5 — The status text (header, fitted slot table, queue, needs you, held, today)

**Files:** scripts/cplat/dispatch_status_text.py, scripts/cplat/dispatch_view.py, tests/cplat/test_dispatch_status_text.py, tests/cplat/test_dispatch_view.py, tests/cplat/test_167_steering.py, tests/cplat/test_264_caller_hold_dispatch.py
**Covers:** AC-272.1, AC-272.2, AC-272.3, AC-272.4, AC-272.5, AC-272.6, AC-272.7, AC-272.10, AC-272.11
**Goal:** the view of design.md "The view (text)", line for line.

**Implementation notes:**
- `dispatch_status_text.render(doc, *, all_items=False, width=None) -> str`; `width()` returns `shutil.get_terminal_size().columns`
  when `sys.stdout.isatty()`, else None. `dispatch_view.render_status(doc, *, all_items=False, width=None)` delegates; reuse
  `plan_line`, `cost_line`, `_hold_line`, `_slots_line`, `_remote_lines`, `_held_line`, `_tag`, `_one_line` from `dispatch_view`
  (import them; do not copy).
- Header order with `release hold:` as the second line (AC-198.9); `starts:` lines from `doc["starts"]`; idle line from
  `doc["idle"]`; warnings and hints move to the tail before `usage unknown:`.
- Slot table: columns padded, two-space separators, trailing spaces stripped; name fitting per design.md "Fitting"; quiet rows
  followed by `    log: <path>`; `waiting: <command>` cell; pr `#<n>` from the URL.
- Queue: `queue: no cycle yet (cplat dispatch plan shows the candidates)` when `doc["last_cycle"]` is null; else up to 10 lines
  and the `+<k> more` line unless `all_items`; roadmap tag appended to queue and held lines as today.
- `needs you (<n>):` / `needs you: nothing`, `held (<n>):` (held reasons not queued and not needing a person), `escalated today`
  unchanged, then `usage unknown:`, `last cycle:`, the platform line, and the `today (...)` line last; the `tokens today` line goes.
- Rewrite the pinned old-format assertions: `test_dispatch_view.py` (`#4  fix  single`, `#5  blocked (#1 is open)`, unit id,
  `splitlines()[1] == "slots: ..."`) to the new lines; `test_167_steering.py` line 151 needles `issue-1.1`/`issue-2.1` to the
  items and the queue line of `#4` with `waits for: blocked (#1 is open)`; `test_264_caller_hold_dispatch.py` line 84 to
  `#1  <title>  held: <REASON>` and the needs-you hold line.
- Unit tests: each header variant, idle reasons, table at width None / 80 / 40 (name never below 12), quiet and waiting cells,
  remote rows, 14 vs 10 queued, needs you empty and full, held split, last line is `today (`.

**Done when:** `tests/cplat/test_dispatch_status_text.py` and every existing test that runs `cplat dispatch status` text
(`test_167_*`, `test_184_dispatch_slots.py`, `test_198_hold_cmd.py`, `test_202_dispatch.py`, `test_210_*`, `test_245_*`,
`test_262_plan.py`, `test_264_*`, `test_265_*`, `test_dispatch_view*`) pass.

## t6 — cplat dispatch status --all and --watch

**Files:** scripts/cplat/dispatch.py, tests/cplat/test_dispatch_watch.py
**Covers:** AC-272.6, AC-272.8
**Goal:** the two flags of design.md "Command line".

**Implementation notes:**
- Parser: `status` gains `--all` and `--watch` (store_true); module seams `isatty = lambda: sys.stdout.isatty()` and
  `WATCH_EVERY = 30.0` beside `sleep`.
- `_status(repo, as_json, all_items, watch)`: `--watch --json` → `ds.ItemRefused("--watch cannot be combined with --json")`
  first, then not `isatty()` → `ds.ItemRefused("--watch needs a terminal (use cplat dispatch status or --json)")`, before any
  read or output.
- Watch loop: no `_expire_and_publish`; each pass `status_doc(..., readonly=True)`, write `\x1b[H\x1b[2J`, the header line with
  `waits.clock()`-style local `HH:MM:SS`, an empty line, `render_status(doc, all_items=..., width=dispatch_status_text.width())`;
  `sleep(WATCH_EVERY)`; `KeyboardInterrupt` anywhere in the loop returns 0 without a traceback.
- Plain `status` keeps `_expire_and_publish` before the view (order pinned by `test_dispatch_cli_remote.py`).
- Unit tests: both refusals (exit 2, stdout empty), two redraws then Ctrl-C (exit 0), the 30 s sleep, no `gh` call, no model
  call, and an unchanged fingerprint of the state dir during the watch; `--all` passes `all_items=True`.

**Done when:** `tests/cplat/test_dispatch_watch.py` and `tests/cplat/test_dispatch_cli_remote.py` pass.

## t7 — Public JSON page, fixtures, dispatcher guide and changelog fragment

**Files:** docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, docs/dispatch.md, docs/changelog.d/272-status-slots-queue-why.added.md
**Covers:** AC-272.9, AC-272.10
**Goal:** the page lists every added key, the fixtures reach each of them non-null, and the guide describes the new view.

**Implementation notes:**
- `docs/JSON-OUTPUTS.md`, section `cplat dispatch status --json`: one row per added path of design.md (split `idle.free` and
  `idle.total`, every `waiting[].waits_for.*` and `needs_you[].*` and `today.*` and `tasks.done`/`tasks.total` into own rows);
  `Schema: 1` unchanged; the prose names the always-null `slots.remote[]` keys.
- `tests/cplat/support_json_outputs.py` `_status_docs`: a `last_cycle` record with `waiting` (one with `roadmap`), `titles` and
  `needs`; a free slot so `idle` is set; units-file rows with `task:` ids so `tasks` is set; an old log so one unit is quiet; a
  caller hold for `needs_you`; keep every existing document.
- `docs/dispatch.md`: replace the `cplat dispatch status` row and the "While a start is held" sentence with the new view, the
  waits-for reasons, `--all` and `--watch`.
- Fragment `docs/changelog.d/272-status-slots-queue-why.added.md` in the README's format.

**Done when:** `tests/cplat/test_json_outputs_contract.py`, `tests/cplat/test_263_json_outputs_acceptance.py`, the docs link
check and `cplat platform pr-check` pass.
