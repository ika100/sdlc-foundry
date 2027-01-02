---
spec_id: 302-waiting-for-a-drain-ends-when-the-last
shape: platform
spec_hash: 80070b275427
summary: pause --drain --wait returns when the drain is over; dispatch wait, status and a desktop notice show the end of a drain
tasks:
  - id: t1
    title: Drain view, ended units, time format and notice item in dispatch_drain
    files: [scripts/cplat/dispatch_drain.py, tests/cplat/test_dispatch_drain_view.py]
    covers: [AC-302.1, AC-302.5, AC-302.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Dispatch guide and changelog fragment
    files: [docs/dispatch.md, docs/changelog.d/302-drain-wait.added.md]
    covers: [AC-302.1, AC-302.4, AC-302.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: dispatch wait ends a drain that is over, status shows drained since
    files: [scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_status_text.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py]
    covers: [AC-302.4, AC-302.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: The drained notice through the dispatcher's notify pass
    files: [scripts/cplat/dispatch_notify.py, scripts/cplat/notify_config.py, scripts/cplat/notify.py, scripts/cplat/dispatch_cycle.py, docs/notifications.md]
    covers: [AC-302.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: cplat dispatch pause --drain --wait [--timeout S]
    files: [scripts/cplat/dispatch.py, scripts/cplat/dispatch_drain_wait.py, scripts/cplat/waitdetach.py, tests/cplat/test_dispatch_drain_wait.py]
    covers: [AC-302.1, AC-302.2, AC-302.3, AC-302.4]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
---

# Plan — 302 Waiting for a drain ends when the last unit has ended

The contract is in [design.md](design.md): every line, exit code and field below refers to it.

## t1 — Drain view, ended units, time format and notice item in dispatch_drain

**Files:** scripts/cplat/dispatch_drain.py, tests/cplat/test_dispatch_drain_view.py
**Covers:** AC-302.1, AC-302.5, AC-302.6
**Goal:** one module that every reader uses to know whether a drain is current and over, which units ended since it began, and how to print them, so the wait, `dispatch wait`, the status line and the notice say the same.

**Implementation notes:**
- `@dataclass(frozen=True) class Drain: since: str; over_at: str | None` and `current(slug, st=None) -> Drain | None`: None unless `steering.paused == "drain"` and `st["drain"]` is a dict; `over_at` is its `written`.
- `@dataclass(frozen=True) class Ended: unit, item, outcome, reason, ended_at` with `how` (design "`<how>` mapping") and `line` (`  <unit> <item> <how>`); the reason is made one line by a local helper (whitespace collapsed, at most 300 chars), not by importing `dispatch_view`, because t2 makes `dispatch_view` import this module.
- `ended(slug, since, st=None) -> list[Ended]`: history entries whose `ended_at` (local naive ISO) is at or after `since` (UTC `Z` stamp converted to local naive), in history order; an entry without a parseable `ended_at` is left out.
- `counts(ended) -> tuple[int, int, int]` (shipped, escalated, failed).
- `when(utc_iso, now=None) -> str`: local `HH:MM`, or `YYYY-MM-DD HH:MM` when not the day of `now` (default `ds.now()`).
- `notice_item(slug) -> dict | None`: the item of design "Notice `drained`" for a current drain that is over, else None.
- Keep `settle` and `_idle` unchanged; update the module docstring with the new public names.
- Unit tests: the mapping (done, escalated, stuck, lost, no reason), the since filter across a UTC/local offset, `when` today and another day, `notice_item` None while not over and after a plain pause.

**Done when:** the unit tests pass and `devbox run test-fast` stays green (no reader changes yet).

## t5 — Dispatch guide and changelog fragment

**Files:** docs/dispatch.md, docs/changelog.d/302-drain-wait.added.md
**Covers:** AC-302.1, AC-302.4, AC-302.5
**Goal:** the guide names the new command and outputs; readers stop relying on a follow that can miss a drain that is over.

**Implementation notes:**
- Verb table: `cplat dispatch pause [--drain [--wait [--timeout S]]]` with the four results and exit codes (0 DRAINED, 1 LIFTED or wrong use, 2 TIMEOUT, 3 GONE); `cplat dispatch wait` row adds `IDLE: ... drained since <time>` at the end of a drain and exit 3 during a drain without a dispatcher.
- Replace the paragraph at "When a `pause --drain` has run out": wait with `cplat dispatch pause --drain --wait`; say that `cplat events --follow --kind drained --once` only sees a `drained` event written after it starts, so it misses a drain that is already over; keep the link to JSON-OUTPUTS.md.
- Mention the status line `[drain]  drained since <time>`, `drained_since` in `status --json`, and the one desktop notice per drain (`notify.yaml` event `drained`, link notifications.md).
- Fragment `302-drain-wait.added.md` in the format of `docs/changelog.d/README.md`: one entry naming `pause --drain --wait`, the `dispatch wait` change, the status field and the `drained` notice.
- The guide must pass `check_docs` (plain language, as `test_173_docs.py` checks).

**Done when:** `devbox run ci` docs checks pass; the acceptance tests of AC-302.1/4/5 that read the guide (if any) pass.

## t2 — dispatch wait ends a drain that is over, status shows drained since

**Files:** scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_status_text.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py
**Covers:** AC-302.4, AC-302.5
**Goal:** `cplat dispatch wait` stops waiting for a full queue once a drain is over, exits 3 during a drain without a dispatcher, and `status` shows the end of a drain in text and JSON.

**Implementation notes:**
- Extract `open_lines(slug) -> tuple[int, list[str]]` from `check` (the running and building remote lines after `TIMEOUT:`); `check` uses it, its output stays byte-identical.
- `check(slug, timeout=None, *, repo=None, gone_for=0.0)` and `wait_result(slug, timeout, *, repo=None, sleep, clock)`: with a repo, `dispatch_drain.settle(repo, slug)` at each look (failure printed to stderr, never raised); then the order of design "`cplat dispatch wait`" steps 1–5.
- `wait_result` keeps the 60 s clock: starts at the first look with a current drain not over and `ds.loop_alive` false, resets when the loop is back or the drain is lifted.
- `IDLE: no unit runs, drained since <when(written)>`, then the ended unit lines, then the existing `no dispatcher loop ...` line when no loop runs.
- `GONE:` lines: the GONE line, `open_lines`, ended units (texts as module constants, shared with t3 through import).
- `status_doc` adds `"drained_since"` (the record's `written` while `dispatch_drain.current` is over, else None); `readonly` unchanged.
- `dispatch_status_text.render`: after `  [drain]` append `  drained since <when(drained_since)>` when `drained_since` is set.
- JSON-OUTPUTS.md: the `drained_since` row of design.md in the `cplat dispatch status --json` table; `support_json_outputs._status_docs` adds one document with a drain that is over (`ds.pause(SLUG, drain=True)` and a set `written`), so the coverage guard of `test_json_outputs_contract.py` reaches the field.
- Existing guards stay green: `test_dispatch_view.py` (no repo: behaviour as before), `test_282_events_dispatch.py` (`IDLE:` first), `test_272_status_view.py`.

**Done when:** the acceptance tests of AC-302.4 that call `dispatch_view.wait_result` with a repo, all of AC-302.5, and `test_json_outputs_contract.py` pass. The CLI-level AC-302.4 tests that run `cplat dispatch wait` pass after t3 (it passes the repo).

## t4 — The drained notice through the dispatcher's notify pass

**Files:** scripts/cplat/dispatch_notify.py, scripts/cplat/notify_config.py, scripts/cplat/notify.py, scripts/cplat/dispatch_cycle.py, docs/notifications.md
**Covers:** AC-302.6
**Goal:** the first cycle after a drain is over sends one notice per drain, to the desktop by default, delayed by quiet hours, dropped when the drain is lifted first.

**Implementation notes:**
- `notify_config.EVENTS` and `DESKTOP_INSTANT` add `drained`; `GITHUB_INSTANT` does not; `cells_for` forces nothing for it.
- `notify.events_of`: `drained` joins the `("idle", "slow", "reminder")` branch (title = reason, text = detail).
- `dispatch_notify.KINDS` and `SYSTEM_KINDS` add `drained`; `notify_pass` appends `dispatch_drain.notice_item(slug)` (when not None) to the items next to the reminders and passes `defer=("idle", "slow", "reminder", "drained")`; docstrings updated.
- `dispatch_cycle.run_cycle`: move the `dispatch_drain.settle` block before the notify block (same try/except), so the cycle that records the drain also notifies.
- No change to `notify.process`: the id per drain, the persisted state, resolving a gone item and the quiet `defer` already give "once, also after a restart", "delayed" and "dropped".
- docs/notifications.md: `drained` row in the events table ("a drain is over: no unit runs any more (sent by the dispatcher, desktop only by default)"), the "Who notifies" sentence, and the quiet-hours sentence that lists delayed events (`test_273_console_removed.py` checks every event is named).
- Check the notify tests that pin `recommended()` or `EVENTS` still pass; adjust only by a code change here, not by editing acceptance tests.

**Done when:** the acceptance tests of AC-302.6 and the existing notify and dispatcher notify tests pass.

## t3 — cplat dispatch pause --drain --wait [--timeout S]

**Files:** scripts/cplat/dispatch.py, scripts/cplat/dispatch_drain_wait.py, scripts/cplat/waitdetach.py, tests/cplat/test_dispatch_drain_wait.py
**Covers:** AC-302.1, AC-302.2, AC-302.3, AC-302.4
**Goal:** one command that drains and returns when the drain is over, with how each unit ended; a detached wait under `cplat headless`.

**Implementation notes:**
- `dispatch_drain_wait.wait(repo, slug, since, timeout, *, sleep=time.sleep, clock=time.monotonic) -> tuple[int, list[str]]`: the loop and the result table of design "`cplat dispatch pause --drain --wait`"; `POLL = 2.0`, `GONE_AFTER = 60.0`, `TIMEOUT_MIN, TIMEOUT_MAX = 1, 7200`; settle at each look; never touches dispatcher events.
- Parser: `pause` gains `--wait` (store_true) and `--timeout` (str, default None, so its presence is known).
- `_pause(repo, drain, wait, timeout)`: the three checks of the contract first (stderr `ERROR: ...`, return 1, before `dispatch_policy.load` and `ds.pause`); then as today; with `--wait` read `dispatch_drain.current(slug).since` after `ds.pause` and run the wait inside `waits.record(repo, "dispatch pause --wait", body)` with result words `reached`, `lifted`, `timeout`, `gone`.
- `_wait`: pass `repo=repo` to `dispatch_view.wait_result`; result word `gone` for exit 3.
- Module docstring of `dispatch.py`: the `pause` line shows `[--drain [--wait [--timeout S]]]`; the `wait` line names exit 3.
- `waitdetach._matches`: `("dispatch", "pause")` only with `--wait` in argv (a `_PAUSE` rule like `_NEXT`); update the comment above `WAIT_COMMANDS`. `test_wait_commands_listed.py` must map the record name `dispatch pause --wait`.
- Unit tests with a fake clock: already over (returns at once, with and without a loop), lifted, lifted and drained again (new since → LIFTED), gone after 60 s but not after a 30 s loop gap, timeout then a second call counting the same ended units.

**Done when:** the acceptance tests of AC-302.1, AC-302.2, AC-302.3 and the CLI-level ones of AC-302.4 pass, with `test_wait_commands_listed.py`, `test_202_wait_detach.py` and `test_282_events_dispatch.py` green.
