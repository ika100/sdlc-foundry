---
spec_id: 271-the-dispatcher-raises-idle-slow-and
shape: platform
spec_hash: 94c7894c9fd0
summary: A watchdog in each dispatcher cycle raises idle and slow needs and reminds unanswered escalation/stuck needs up to 3 times, delayed by quiet hours, routed through new notify events idle, slow and reminder, configured under watchdog in dispatch.yml, shown in status and the digest
tasks:
  - id: t1
    title: Notify events idle, slow, reminder and deferred quiet-hour kinds
    files: [scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_notify.py, tests/cplat/test_271_notify_unit.py]
    covers: [AC-271.6, AC-271.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Policy mapping watchdog with range checks
    files: [scripts/cplat/dispatch_policy.py, tests/cplat/test_167_policy_plan.py, tests/cplat/test_271_policy_unit.py]
    covers: [AC-271.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: dispatch_watchdog module (idle, slow, reminders, digest lines) and history mode
    files: [scripts/cplat/dispatch_watchdog.py, scripts/cplat/dispatch_units.py, tests/cplat/test_271_watchdog_unit.py]
    covers: [AC-271.1, AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: Wire the watchdog into the cycle, needs file, notify pass and digest
    files: [scripts/cplat/dispatch_notify.py, scripts/cplat/dispatch_cycle.py, tests/cplat/test_dispatch_notify.py, tests/cplat/test_273_console_removed.py, tests/cplat/test_271_cycle_unit.py]
    covers: [AC-271.1, AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.6, AC-271.7, AC-271.9]
    parallel_safe: false
    depends_on: [t1, t3]
    done: true
  - id: t5
    title: Status watchdog line and JSON field, plan flattening, public JSON page
    files: [scripts/cplat/dispatch_view.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_271_status_unit.py]
    covers: [AC-271.8]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t6
    title: Dispatcher and notification guides, changelog fragment
    files: [docs/dispatch.md, docs/notifications.md, docs/changelog.d/271-dispatcher-watchdog.added.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
---

## t1 — Notify events idle, slow, reminder and deferred quiet-hour kinds

**Files:** scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_notify.py, tests/cplat/test_271_notify_unit.py
**Covers:** AC-271.6, AC-271.9
**Goal:** `notify.yaml` knows `idle`, `slow` and `reminder`, each desktop and GitHub instant in the Recommended preset. `notify.process` can delay chosen kinds through quiet hours instead of holding them for the digest (design.md, Contract, "Notifications").

**Implementation notes:**
- `notify_config`: append the three events to `EVENTS`, `GITHUB_INSTANT` and `DESKTOP_INSTANT`. `cells_for` stays as it is: `PLATFORM_ESCALATION` applies to `escalation` only.
- `notify.events_of`: add a branch for `idle`, `slow` and `reminder`, with title = `reason`, and text = `detail` or `reason`. A reminder's text appends `\n<command>` when there is a command. `repo` comes from `object.repo`, else `cwd_repo`.
- `process(..., defer=())`, passed on to `_process`. In quiet hours, an instant cell of an event in `defer` writes no `sent` record and appends the channel to `out["quiet"]`. Every other event keeps the `HELD` behaviour.
- `tests/cplat/test_notify.py`: extend its `EVENTS` list.
- Unit tests:
  - the preset cells of the three events;
  - a `platform` escalation stays desktop only, and a `reminder` of the same repo goes to GitHub;
  - a deferred event in quiet hours is sent by the first pass after the window, while a non-deferred one stays `held`;
  - `notify.yaml` can set `events.idle.github: off`.

**Done when:** `devbox run test-fast -- tests/cplat/test_notify.py tests/cplat/test_271_notify_unit.py tests/cplat/test_179_platform_notify.py tests/cplat/test_264_notify_unit.py` passes.

## t2 — Policy mapping watchdog with range checks

**Files:** scripts/cplat/dispatch_policy.py, tests/cplat/test_167_policy_plan.py, tests/cplat/test_271_policy_unit.py
**Covers:** AC-271.8
**Goal:** `.platform/dispatch.yml` accepts `watchdog: {remind_after, idle_after, slow_factor}` with the defaults and the exact error lines of design.md, Contract, "Policy".

**Implementation notes:**
- Add `watchdog` to `DEFAULTS` and its three leaves to `DEFAULTED_KEYS`. Validate in `_validate` through `_mapping` (unknown key) and `_bad`. Durations go through `autonomy.parse_duration`, with a ValueError or a non-string mapped to `_bad`. Compare against the minimum `timedelta`. Store the value as written (the string).
- `slow_factor`: an int or float, not a bool, finite and `>= 1.5`.
- `tests/cplat/test_167_policy_plan.py`: the full-default `values` dict gains `"watchdog": {"remind_after": "2h", "idle_after": "30m", "slow_factor": 2}`.
- Unit tests: each error line (20m, 5m, 1.4, `true`, `120`, unknown key); the defaults and the defaulted keys; a valid file.

**Done when:** `devbox run test-fast -- tests/cplat/test_271_policy_unit.py tests/cplat/test_167_policy_plan.py tests/cplat/test_202_dispatch.py` passes, and the AC-271.8 policy acceptance tests pass.

## t3 — dispatch_watchdog module (idle, slow, reminders, digest lines) and history mode

**Files:** scripts/cplat/dispatch_watchdog.py, scripts/cplat/dispatch_units.py, tests/cplat/test_271_watchdog_unit.py
**Covers:** AC-271.1, AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.7
**Goal:** the library of design.md, Contract: `settings`, `check`, `reminders`, `open_rows` and `digest_lines`, with the state section `watchdog`. It is pure apart from `ds.update`, and acts on no unit.

**Implementation notes:**
- `settings(policy)`: read `policy.values.get("watchdog")` with fallback to the defaults (constants as in the contract).
- `check`:
  - Idle reads `ds.load(slug)["last_cycle"]` (queue, held, slots), `out.why_not` and `out.started`, and `gate.max_running`.
  - `ship_slots` is `policy.values.get("ship_slots", 1)`. The ship units counted are the not-ended local units of kind ship plus `dispatch_claims.slot_rows` of kind ship.
  - The idle need text and id follow the contract exactly. Close the need, record its span and log it as the contract says.
- Slow:
  - The baseline comes from `state["history"]` (outcome `done`, same kind and mode, the last 10 by `ended_at`, at least 3, else 5 h). An entry without `mode` counts as `single` for `fix` and is skipped otherwise.
  - The phase comes from `dispatch_view._phase(unit)`. The need is raised once per unit id and closed when the unit ends or its file is gone.
- `reminders`:
  - The rules and texts are those of the contract. It takes `notify_state` (a dict) and `kinds`, so the module never imports `dispatch_notify`.
  - Reminders advance only outside `notify.in_quiet_hours(cfg, now)`, and at most 3 per need. Records of answered, resumed or skipped needs are dropped, and records of hidden (unavailable) kinds are kept.
- `open_rows` and `digest_lines` follow the contract's formats. Prune entries older than 90 days, and cap `log` at 200 entries and `spans` at 500.
- All time comes from `ds.now()`.
- `dispatch_units._end`: the `history_add` entry gains `"mode": unit.get("mode")`.
- Unit tests:
  - idle raised at 30 min and not at 29; reset by a start;
  - closed by an empty queue, by pause and by a budget hold (no need raised);
  - `ship-busy` counts as waiting, and a ship row with no ship room does not;
  - the reasons text;
  - slow with a median and with the fallback; once per unit; closed at the end of the unit;
  - reminders at 2 h, 4 h and 6 h, then none; none in quiet hours, then one after the window;
  - none for a dropped or gone need;
  - the digest lines and the idle hours.

**Done when:** `devbox run test-fast -- tests/cplat/test_271_watchdog_unit.py tests/cplat/test_dispatch_units.py tests/cplat/test_dispatch_state.py` passes.

## t4 — Wire the watchdog into the cycle, needs file, notify pass and digest

**Files:** scripts/cplat/dispatch_notify.py, scripts/cplat/dispatch_cycle.py, tests/cplat/test_dispatch_notify.py, tests/cplat/test_273_console_removed.py, tests/cplat/test_271_cycle_unit.py
**Covers:** AC-271.1, AC-271.2, AC-271.3, AC-271.4, AC-271.5, AC-271.6, AC-271.7, AC-271.9
**Goal:** each cycle runs the watchdog, writes its needs, notifies them with reminders and deferral, and the digest has the section Watchdog (design.md, Contract, "Notifications", "digest_lines").

**Implementation notes:**
- `dispatch_notify`:
  - `KINDS` and `SYSTEM_KINDS` as in the contract.
  - `write_needs(..., watchdog=None)`: with None, keep the old `idle`/`slow` items; with a list, replace them.
  - `notify_pass(repo, slug, doc=None, *, policy=None)`:
    - Read the inbox once.
    - Load the policy when it is None (defaults on `PlatformError`).
    - Read the notify state with `notify.load_state(notify_path(slug))`.
    - Append `dispatch_watchdog.reminders(...)`, limited to `notify_kinds(repo)`.
    - Call `notify.process(..., defer=("idle", "slow", "reminder"))`.
  - `_sections`: add `"Watchdog": dispatch_watchdog.digest_lines(st, last, ds.now())` after Queue. The lines already carry the `- ` prefix, so add no second one.
- `dispatch_cycle.run_cycle`:
  - After `_record`: `wd = dispatch_watchdog.check(repo, slug, policy, out, sched.gate, final)`.
  - Then `write_needs(slug, needs + new_needs, issues, watchdog=wd)` and `notify_pass(repo, slug, policy=policy)`.
  - A watchdog exception is printed as `watchdog failed: <first line>` on stderr and never stops the cycle.
- `tests/cplat/test_273_console_removed.py`: the pinned `KINDS` and `SYSTEM_KINDS` tuples gain the new kinds.
- Unit tests:
  - a cycle with an idle situation over two clock steps writes the `idle` item and notifies it once;
  - a slow unit is notified once and resolved at its end;
  - an escalation is reminded on GitHub in a `platform` repo while its first notice stayed desktop only;
  - a started, landed or done unit sends nothing, and the spec 167 notice texts are unchanged;
  - the digest shows Watchdog.

**Done when:** `devbox run test-fast -- tests/cplat/test_271_cycle_unit.py tests/cplat/test_dispatch_notify.py tests/cplat/test_273_console_removed.py tests/cplat/test_167_budget_inbox.py tests/cplat/test_264_caller_hold.py tests/cplat/test_dispatch_remote.py` passes, and the spec 271 acceptance tests of AC-271.1 to AC-271.7 and AC-271.9 pass.

## t5 — Status watchdog line and JSON field, plan flattening, public JSON page

**Files:** scripts/cplat/dispatch_view.py, docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, tests/cplat/test_271_status_unit.py
**Covers:** AC-271.8
**Goal:** `cplat dispatch status` shows `watchdog: <kind> <item>, …` and `--json` carries `watchdog[]`. `plan` prints the three policy leaves. The public page documents the additions.

**Implementation notes:**
- `status_doc`: `"watchdog"` holds the rows built from `state.get("watchdog")` exactly as `open_rows` in the contract. Build them inline here and do not import `dispatch_watchdog`, so this task does not wait for t3. The same row shapes apply; the t4 cycle test checks both agree.
- `render_status`: the line goes after the escalated-today lines, only when the list has rows.
- `_flat`: add `"watchdog"` to the keys flattened as `key.leaf`.
- `docs/JSON-OUTPUTS.md`:
  - add the five `watchdog` rows of the contract to `cplat dispatch status --json`;
  - add `idle` and `slow` to the meaning of `items[].kind` under `cplat needs --json`;
  - change no `Schema:` line, and write no spec numbers.
- `tests/cplat/support_json_outputs.py`: the status fixture gets one watchdog row, so every row is checked with a non-null value.
- Unit tests: no line without notices; the line with idle, slow and reminder; the JSON field; plan text `watchdog.remind_after: 2h (default)`.

**Done when:** `devbox run test-fast -- tests/cplat/test_271_status_unit.py tests/cplat/test_dispatch_view.py tests/cplat/test_json_outputs_contract.py` passes, and the AC-271.8 status acceptance tests pass.

## t6 — Dispatcher and notification guides, changelog fragment

**Files:** docs/dispatch.md, docs/notifications.md, docs/changelog.d/271-dispatcher-watchdog.added.md
**Covers:** (none)
**Goal:** the guides explain the watchdog. The changelog fragment announces it.

**Implementation notes:**
- `docs/dispatch.md`: a section on the watchdog with:
  - idle (what counts, what does not: paused, budget or plan stop);
  - slow (the baseline, the 5 h fallback; never acts on a unit);
  - reminders (every `remind_after`, at most 3, quiet hours delay them);
  - the `watchdog:` policy keys with defaults and minimums;
  - the status line.
- `docs/notifications.md`: rows `idle`, `slow` and `reminder` in the events table. "Who notifies": the dispatcher sends them, in system repos too. "Platform repo escalations": reminders go to GitHub as well. "Quiet hours": these three are delayed, not put in the digest.
- Fragment (format in `docs/changelog.d/README.md`): a bold one-sentence summary ending `(#271).`, then the three notices, the defaults and the `notify.yaml` events.
- No plugin file changes, so no plugin version bump.
- Run `uv run --with-requirements requirements-test.txt python scripts/check-docs.py docs/dispatch.md docs/notifications.md` and `python3 scripts/check-links.py`.

**Done when:** the docs and link checks pass, and `cplat platform pr-check` finds the fragment.
