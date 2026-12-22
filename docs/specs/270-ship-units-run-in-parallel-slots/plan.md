---
spec_id: 270-ship-units-run-in-parallel-slots
shape: platform
spec_hash: f1ae64047f08
summary: Up to ship_slots ship units run at once, held apart by an overlap check on their plan files, counted with remote claims, capped by pace and the cost reservation, isolated per worktree, and reported per day
tasks:
  - id: t1
    title: Policy key ship_slots (default 1, 1..slots); the platform repo sets 2
    files: [scripts/cplat/dispatch_policy.py, tests/cplat/test_dispatch_policy_ship_slots.py, .platform/dispatch.yml]
    covers: [AC-270.1, AC-270.2]
    parallel_safe: true
    depends_on: []
  - id: t2
    title: dispatch_slots — ShipSlots, plan files, overlap, live claims, pace cap, cost reservation
    files: [scripts/cplat/dispatch_slots.py, scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, tests/cplat/test_dispatch_slots_unit.py]
    covers: [AC-270.1, AC-270.4, AC-270.7, AC-270.8, AC-270.10]
    parallel_safe: true
    depends_on: [t1]
  - id: t3
    title: The cycle, the filler and the preview schedule ship units through ShipSlots; reason overlaps; waits observed
    files: [scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_ready.py, tests/cplat/test_dispatch_cycle_ship_slots_unit.py]
    covers: [AC-270.1, AC-270.2, AC-270.4, AC-270.7, AC-270.8, AC-270.9, AC-270.10]
    parallel_safe: true
    depends_on: [t1, t2, t6]
  - id: t4
    title: status and plan show slots.ship and the ship units line
    files: [scripts/cplat/dispatch_view.py, docs/JSON-OUTPUTS.md, tests/cplat/test_dispatch_view_ship_slots_unit.py]
    covers: [AC-270.1, AC-270.2, AC-270.8, AC-270.10]
    parallel_safe: true
    depends_on: [t2]
  - id: t5
    title: A shared git ref lock is waited out for up to 30 s; the land of a second branch merges the moved main
    files: [scripts/cplat/gitlock.py, scripts/cplat/core.py, scripts/cplat/land_merge.py, tests/cplat/test_gitlock_shared_unit.py]
    covers: [AC-270.5, AC-270.6]
    parallel_safe: true
    depends_on: []
  - id: t6
    title: Wait intervals of ship-busy and overlaps holds become dispatch-wait follow-ups
    files: [scripts/cplat/dispatch_waits.py, scripts/cplat/runs.py, tests/cplat/test_dispatch_waits_unit.py]
    covers: [AC-270.9]
    parallel_safe: true
    depends_on: []
  - id: t7
    title: runs report shows shipped specs, ship units at once and wait hours per day
    files: [scripts/cplat/runs_report.py, tests/cplat/test_runs_report_parallel_ships_unit.py]
    covers: [AC-270.9]
    parallel_safe: true
    depends_on: []
  - id: t8
    title: ADR amending ADR-088, dispatch guide, changelog fragment
    files: [docs/adr/README.md, docs/adr/088-a-dispatcher-schedules-orchestrator-runs-from-a-policy-file.md, docs/dispatch.md, docs/changelog.d/270-ship-units-run-in-parallel-slots.added.md]
    covers: [AC-270.1, AC-270.4]
    parallel_safe: true
    depends_on: []
  - id: t9
    title: Every unit process gets its own TMPDIR and no automatic git gc
    files: [scripts/cplat/dispatch_isolation.py, scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_isolation_unit.py]
    covers: [AC-270.3, AC-270.6]
    parallel_safe: true
    depends_on: []
---

## t1 — Policy key ship_slots (default 1, 1..slots); the platform repo sets 2

**Files:** scripts/cplat/dispatch_policy.py, tests/cplat/test_dispatch_policy_ship_slots.py, .platform/dispatch.yml
**Covers:** AC-270.1, AC-270.2
**Goal:** the policy accepts `ship_slots`, an integer from 1 to the file's `slots`, with default 1. The platform repo opts in with 2
(A6). Contract: design.md, Policy.

**Implementation notes:**
- Add `"ship_slots": 1` to `DEFAULTS` and `"ship_slots"` to `DEFAULTED_KEYS`. In `_validate`, after `slots`, check
  `_int("ship_slots", top["ship_slots"], 1, out["slots"])`, so the error reads `ship_slots: 5 is not allowed (allowed: an integer 1..4)`.
- Module docstring: name `ship_slots`.
- `.platform/dispatch.yml`: add `ship_slots: 2` after `slots: 4`, with a comment: 3 after one week without a stop caused by parallel
  units (A6).
- Unit tests: default and `defaulted`, a valid value, 0, `slots + 1`, a bool, and the repo's own file loading.

**Done when:** the policy parts of the AC-270.1 and AC-270.2 acceptance tests pass, `tests/cplat/test_210_policy.py` passes
unchanged, and the new unit tests pass.

## t2 — dispatch_slots: ShipSlots, plan files, overlap, live claims, pace cap, cost reservation

**Files:** scripts/cplat/dispatch_slots.py, scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, tests/cplat/test_dispatch_slots_unit.py
**Covers:** AC-270.1, AC-270.4, AC-270.7, AC-270.8, AC-270.10
**Goal:** one module answers five questions:
- how many ship units may run;
- which ones hold a ship slot (local units and live remote claims);
- whether a candidate's plan files overlap a holder's;
- the pace cap;
- whether the daily USD limit still covers one more ship unit.

Contract: design.md, `dispatch_slots`, Remote claims, Pace cap, Cost reservation.

**Implementation notes:**
- `dispatch_slots.py` (new), with the API of the design. `build` takes the local holders from `units` (kind ship, status not in
  `dispatch_ready.ENDED`, in `started_at` order), then `live_claims(slug, now)`.
- `plan_files` parses the front matter with `dispatch_backlog._split`. It drops tasks with `done: true` and tasks with `repo:`
  (gitops), and normalises entries. `overlapping` returns the candidate's matching paths, sorted.
- `busy()`: `", ".join(h.name for h in holders)` when `len(holders) >= cap`. `overlap()`: the first holder with files that
  overlap, as `"<name>: <up to 3 paths>"`.
- `total(policy, state)` = `min(policy.values.get("ship_slots", 1), effective slots)`. Read the effective slots the way
  `dispatch_cycle.effective_slots` does (a copy of its 3 lines), because `dispatch_cycle` will import this module.
- `dispatch_pace.py`: `Pace.week_burn: float | None = None`, computed in `pace()` from the seven-day history as the design says.
  `doc()` stays unchanged (no public field).
- `dispatch_gate.py`: `Gate.pace: object | None = None`, set to the `Pace` in mode plan. No other change.
- `estimate_usd` and `budget_short` read `state["history"]`, `state["ledger"]` and `state["counted_usd"]`, and format with
  `dispatch_gate.usd`.
- Unit tests:
  - overlap by file, by directory entry (trailing `/` and an existing directory), and by glob;
  - done tasks and gitops tasks are ignored, and an unparsable plan gives None;
  - claims: live, expired and reported;
  - `busy` with N = 1 names the one unit, exactly as `dispatch_ready.ship_busy_unit`;
  - the pace cap at a projection below and above the target, clamped to 1;
  - the reservation with `per_unit.cost`, with history, and with no estimate;
  - `week_burn` from a fixture history.

**Done when:** the unit tests pass, and `tests/cplat/test_210_pace_module.py` and `tests/cplat/test_210_gate.py` pass unchanged.

## t3 — The cycle, the filler and the preview schedule ship units through ShipSlots; reason overlaps; waits observed

**Files:** scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_ready.py, tests/cplat/test_dispatch_cycle_ship_slots_unit.py
**Covers:** AC-270.1, AC-270.2, AC-270.4, AC-270.7, AC-270.8, AC-270.9, AC-270.10
**Goal:** a cycle starts ship units until `cap` holders run. After that it holds the next ship candidate:
- as `ship-busy`, only when the cap is reached;
- as `overlaps (<holder>: <paths>)`, when its plan files overlap a holder's;
- as `budget`, when the daily USD limit cannot cover it.

`plan`, `next` (`preview`) and the filler window follow the same rule. Without `ship_slots` the decisions are those of today.
Contract: design.md, Held reasons, Decisions.

**Implementation notes:**
- `dispatch_ready.py`:
  - `REASONS` gains `"overlaps"` after `"ship-busy"`;
  - add `hold_overlaps(v, detail)` and `ship_units(units) -> list[str]` (ids in start order);
  - keep `ship_busy_unit` (other callers and tests use it);
  - update the docstring.
- `_schedule`: build `ships = dispatch_slots.build(repo, slug, policy, state, units, gate)` once, in place of
  `ship_unit`/`ship_taken`. For a ship candidate, after the budget-hold check:
  1. `ships.busy()` → `hold_ship_busy`;
  2. `ships.overlap(dispatch_slots.candidate_files(cand))` → `hold_overlaps`;
  3. `dispatch_slots.budget_short(...)` → `_held(v, "budget", detail)`.

  Each check `continue`s, then the existing steps run. After a start, call `ships.take(cand.item, files)` instead of setting
  `ship_taken`.
- `_fill(..., ships, ...)` takes the same object and uses the same three checks. Its `ship_unit` parameter goes away.
- `preview`: build `ShipSlots` the same way (no agent call). `after` is the `busy()` or `overlap()` holder name, as a ref through
  `_ref` (a holder name `spec-259.1` gives `spec 259`). A ship that is neither busy nor overlapping calls `take` and gets
  `after: None`.
- `_record`: `last_cycle["slots"]["ship"] = ships.doc()` (pass the doc in through `CycleResult`, a new field `ship: dict`). Then call
  `dispatch_waits.observe(slug, out.held, ds.now())` inside `try/except Exception`, printing `waits not recorded: <first line>` to
  stderr.
- Update the module docstring (the `_schedule` order).
- Unit tests, with the seams of `tests/cplat/test_167_units.py` (fake `du.start`, units written as files):
  - N = 2 starts two ship units and holds the third `ship-busy (<id1>, <id2>)`;
  - without the key, the second is held with the one id (guard);
  - an overlap is held while a non-overlapping later spec starts;
  - a spec without a plan starts;
  - a live claim counts as a holder and its overlap holds;
  - a pace cap of 1 with one unit running holds the next;
  - a reservation shortfall gives `budget`;
  - `preview` `after` values.

**Done when:** the acceptance tests of AC-270.1, AC-270.2, AC-270.4, AC-270.7, AC-270.8 and AC-270.10 that drive a cycle or `plan`
pass. `tests/cplat/test_167_units.py`, `tests/cplat/test_dispatch_ready.py`, `tests/cplat/test_dispatch_view.py`,
`tests/cplat/test_210_filler_units.py` and `tests/cplat/test_196_dispatch_order.py` pass unchanged, and the new unit tests pass.

## t4 — status and plan show slots.ship and the ship units line

**Files:** scripts/cplat/dispatch_view.py, docs/JSON-OUTPUTS.md, tests/cplat/test_dispatch_view_ship_slots_unit.py
**Covers:** AC-270.1, AC-270.2, AC-270.8, AC-270.10
**Goal:** `cplat dispatch status` prints `ship units: <k> of <N>`, with ` (pace)` when pace lowers the cap. Both JSON documents
carry `slots.ship`, and remote claims are counted in `k`. Contract: design.md, `cplat dispatch status` and `plan`.

**Implementation notes:**
- `slots_doc` (plan) and `status_doc` add `"ship": dispatch_slots.build(repo, slug, policy, st, units, g, read_plans=False).doc()`.
  `units` is the list `_running` returns (the #1329 filter stays).
- `render_status`: after `_slots_line`, append the line when `doc["slots"]["ship"]["configured"]`.
- `docs/JSON-OUTPUTS.md`: add the seven `slots.ship*` rows of the design to the `cplat dispatch status --json` and
  `cplat dispatch plan --json` tables, right after `slots.total`. Keep `Schema: 1`, because the change only adds fields (AC-265.9,
  spec 263).
- Unit tests:
  - the line with and without `configured`;
  - the `(pace)` suffix;
  - a claim counted;
  - `json_outputs.check_output` passes for a status and a plan document with `slots.ship`.

**Done when:** the status parts of the AC-270.1, AC-270.8 and AC-270.10 acceptance tests pass, and so do
`tests/cplat/test_json_outputs_unit.py`, `tests/cplat/test_json_outputs_contract.py`,
`tests/cplat/test_263_json_outputs_acceptance.py`, `tests/cplat/test_dispatch_view.py` and the new unit tests.

## t5 — A shared git ref lock is waited out for up to 30 s; the land of a second branch merges the moved main

**Files:** scripts/cplat/gitlock.py, scripts/cplat/core.py, scripts/cplat/land_merge.py, tests/cplat/test_gitlock_shared_unit.py
**Covers:** AC-270.5, AC-270.6
**Goal:** a unit's git call that meets another unit's lock in the shared git dir waits for it, for up to 30 s, instead of failing. A
worktree's own `index.lock` keeps the #1155/#1605 handling. The land behaviour that AC-270.5 relies on is proven with two branches.
Contract: design.md, Shared git locks.

**Implementation notes:**
- `gitlock.py`: `SHARED_LOCK_MAX_WAIT = 30.0`, and `shared_lock(said, cwd)` with the two patterns of the design. A path inside
  `git_dir(cwd)` is not shared, and neither is an `index.lock`. Update the module docstring.
- `core._run`: after the stale `index.lock` branch, retry a failed `git` call whose output `shared_lock` matches, with backoff
  1, 2, 4, 8, … s and the one line per wait. Use the module's `sleep` seam, so tests do not sleep.
- `land_merge.py`: no change is expected. ADR-089 already merges `origin/main` under the lock and checks the merged head, and spec
  266 already sends a conflict back to the build. Edit it only if the AC-270.5 acceptance test shows a gap, and name the gap in the
  commit.
- Unit tests:
  - a `refs/remotes/origin/main.lock` and a `packed-refs.lock` in the common dir block a fake git call twice, then let it pass;
  - a lock held longer than 30 s fails with the original error;
  - an `index.lock` in another worktree's git dir does not block a git call in this worktree (real git, two worktrees).

**Done when:** the acceptance tests of AC-270.5 and AC-270.6 pass, and so do `tests/cplat/test_gitlock.py`,
`tests/cplat/test_148_transient_errors.py`, `tests/cplat/test_push_retry_500.py`, `tests/cplat/test_land_merge_unit.py`,
`tests/cplat/test_land_merge_take_theirs.py` and the new unit tests.

## t6 — Wait intervals of ship-busy and overlaps holds become dispatch-wait follow-ups

**Files:** scripts/cplat/dispatch_waits.py, scripts/cplat/runs.py, tests/cplat/test_dispatch_waits_unit.py
**Covers:** AC-270.9
**Goal:** the hours a ready spec waits as `ship-busy` or `overlaps` reach the run store, split per local day, so the runs report can
sum them. Contract: design.md, Wait follow-up record.

**Implementation notes:**
- `runs.py`: `dispatch_wait(repo, item, spec, reason, start, end) -> str | None`, the same warning contract as `person_answer`.
  The `run_id` is `wait-<12 hex>`, the times are UTC `Z`, and it is listed in the module docstring.
- `dispatch_waits.py` (new): `observe(slug, held, now)` with the open, close, gap and midnight rules of the design. The state
  goes in `ds.update(slug, …)` under the key `waits`. Follow-ups are written after the state update, outside the lock.
- Unit tests, with the clock through `ds.now` and the follow-up writer replaced:
  - open, then close when the hold ends;
  - a reason change gives two records;
  - a gap of 20 minutes closes at `seen`;
  - a midnight split;
  - other reasons are ignored.

**Done when:** the new unit tests pass, and the existing tests of `runs.py` (`tests/cplat/test_telemetry.py`,
`tests/cplat/test_runs_usage_bench.py`) pass unchanged.

## t7 — runs report shows shipped specs, ship units at once and wait hours per day

**Files:** scripts/cplat/runs_report.py, tests/cplat/test_runs_report_parallel_ships_unit.py
**Covers:** AC-270.9
**Goal:** `cplat platform runs report --since 7` shows, per day, the specs shipped, the mean number of ship units running at once,
and the wait hours by reason. Contract: design.md, `cplat platform runs report --since N`.

**Implementation notes:**
- `aggregate_parallel_ships(kept, followups, *, since_days, repo, now) -> dict`. It reads dispatch records with a `dispatch`
  section of kind `ship`, and follow-ups with `followup == "dispatch-wait"` (filtered by `repo` when given). Days are local
  days, and an open record runs until `now`.
- `aggregate()` sets `out["parallel_ships"]`. `render_text` adds the section after the unattended ships, using `_parallel_lines`.
  A spec is shown by its number (the part of the id before the first `-`).
- Unit tests:
  - two overlapping ship records give a mean of 2.0 over their shared hours;
  - shipped counts distinct specs;
  - a wait across midnight is split;
  - a day without ships shows `at once –`;
  - the repo filter applies to follow-ups.

**Done when:** the AC-270.9 acceptance test passes, and `tests/cplat/test_runs_report.py`, `tests/cplat/test_runs_report_131.py`,
`tests/cplat/test_runs_report_pr_wait.py` and `tests/cplat/test_runs_report_unclassified.py` pass unchanged together with the new
unit tests.

## t8 — ADR amending ADR-088, dispatch guide, changelog fragment

**Files:** docs/adr/README.md, docs/adr/088-a-dispatcher-schedules-orchestrator-runs-from-a-policy-file.md, docs/dispatch.md, docs/changelog.d/270-ship-units-run-in-parallel-slots.added.md
**Covers:** AC-270.1, AC-270.4
**Goal:** the decision and the new key, reason and status line are documented where people read them. Contract: design.md,
Decisions.

**Implementation notes:**
- Run `cplat adr add ship-units-run-in-parallel-slots --decision "Up to ship_slots ship units run at once per repo; a ready spec whose plan files overlap a running ship unit's (or a live remote claim's) waits as overlaps"`.
  Never number the ADR by hand. The command writes `docs/adr/<n>-ship-units-run-in-parallel-slots.md` and the README row, and
  that new file belongs to this task. Fill in its MADR sections:
  - **context:** the 2026-12-21/22 numbers in the spec's Problem;
  - **decision:** `ship_slots` with default 1, the overlap hold on not-done plan files, remote claims counted while their lease
    lives (the `state.json["claims"]` record of design.md, which spec 265 writes);
  - **rejected option:** no overlap check, relying on the spec 266 re-plan at land (A2);
  - **consequences:** landing ship units hold a ship slot but no build slot; pace and the cost reservation lower new ship starts
    only.
- ADR-088: one line under Consequences, `Amended by ADR-<n> (spec 270): up to ship_slots ship units run at once.` The rest stays.
- `docs/dispatch.md`:
  - a `ship_slots` row in the policy table;
  - the `ship-busy` row becomes "`ship_slots` ship units already run (default 1)";
  - a new `overlaps` row: "a running ship unit's plan lists the same files; it starts when that unit ends";
  - a short paragraph under "Units, claims and labels" on parallel ship units: the `ship units: <k> of <N>` status line, pace,
    the cost reservation, remote claims, and per-unit `TMPDIR`.
- Fragment, in the format of `docs/changelog.d/README.md`: a bold summary, what was slow (one ship unit at a time), what happens
  now, and that a repo opts in with `ship_slots`.

**Done when:** `cplat platform pr-check` reports no fragment problem, and `scripts/check-links.py` and `scripts/check-docs.py` pass.

## t9 — Every unit process gets its own TMPDIR and no automatic git gc

**Files:** scripts/cplat/dispatch_isolation.py, scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_isolation_unit.py
**Covers:** AC-270.3, AC-270.6
**Goal:** two ship units on one machine share no temp files (pytest's `basetemp` and every tool that uses `TMPDIR`). They also start
no automatic gc in the common object store, which would hold `packed-refs.lock` for longer than 30 s. Run state, logs and ports are
already per worktree (design.md, Decisions). Contract: design.md, Unit environment.

**Implementation notes:**
- `dispatch_isolation.py` (new): `tmp_dir`, `unit_env` and `remove_tmp` as in the design. `unit_env` keeps any
  `GIT_CONFIG_COUNT` entries the env already has and appends its own after them.
- `dispatch_units.spawn`: `env = dispatch_isolation.unit_env(wt, env)` before `_app_env`. Do the same in `spawn_land`, with the
  unit's worktree.
- `dispatch_units.cleanup`: `dispatch_isolation.remove_tmp(path)` where it removes a unit worktree.
- Unit tests:
  - two worktrees get two different, short (under 40 characters) `TMPDIR`s, created with mode 0700;
  - existing `GIT_CONFIG_*` entries are kept;
  - `git config gc.auto` read under the env gives 0;
  - `spawn` (with `_detach` replaced) passes the env;
  - `cleanup` removes the dir.

**Done when:** the AC-270.3 acceptance test (two units of a fixture repo at once) and the AC-270.6 test on the gc config pass, and
`tests/cplat/test_167_units.py` and `tests/cplat/test_dispatch_units.py` pass unchanged together with the new unit tests.
