---
spec_id: 295-re-plan-a-pr-that-conflicts-with-main
shape: platform
spec_hash: cc76c078a840
summary: "Every conflict with main a ship's land meets goes back to the build unattended: the dispatcher's land of a ship unit uses back_to_build, a refused catch-up is judged by the land's trial merge in ship mode, the land re-plan checks out the branch, merges a diverged remote branch and sets uncommitted changes aside before it starts (else one `the land re-plan could not start:` stop), and a new `replan` unit runs the architect for reopened and unassigned paths"
tasks:
  - id: t1
    title: Ship mode of the land's catch-up (Mode.ship, regenerate settles ahead and already-contains, no "rebase is a human decision")
    files: [scripts/cplat/land_merge.py, scripts/cplat/ship.py, tests/cplat/test_land_merge_ship_mode.py]
    covers: [AC-295.2, AC-295.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The dispatcher's land of a local ship unit goes back to the build
    files: [scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_land_ship_unit.py]
    covers: [AC-295.1, AC-295.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: The land re-plan start checks out, merges a diverged branch, sets changes aside, else stops once
    files: [scripts/cplat/land_replan.py, scripts/cplat/buildcmd.py, scripts/cplat/supervisor.py, tests/cplat/test_land_replan_start_295.py]
    covers: [AC-295.3, AC-295.4, AC-295.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Unit `replan` runs the architect for a land re-plan unattended; the PR block names an assigned path
    files: [scripts/cplat/units.py, scripts/cplat/supervisor.py, scripts/cplat/land_replan.py, scripts/cplat/runs_built.py, plugins/component/references/unit-mode.md, docs/rules/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, tests/cplat/test_units_replan_unit.py]
    covers: [AC-295.6]
    parallel_safe: false
    depends_on: [t3]
    done: true
  - id: t5
    title: Reader docs, ADR-166 consequence, spec 266 changelog line and the changelog fragment
    files: [docs/dispatch.md, docs/run-gates.md, docs/auto-merge.md, docs/adr/166-land-conflict-goes-back-to-build.md, docs/specs/266-a-pr-that-conflicts-with-main-goes-back/spec.md, docs/changelog.d/295-re-plan-a-pr-that-conflicts-with-main.changed.md]
    covers: [AC-295.1, AC-295.2, AC-295.6]
    parallel_safe: true
    depends_on: [t1, t2, t3, t4]
    done: true
---

# Plan — 295 Re-plan a PR that conflicts with main automatically

The contract is in [design.md](design.md). t1, t2 and t3 share no file and run in parallel; t4 shares `supervisor.py` and `land_replan.py` with t3; t5 documents the result.

## t1 — Ship mode of the land's catch-up

**Files:** scripts/cplat/land_merge.py, scripts/cplat/ship.py, tests/cplat/test_land_merge_ship_mode.py
**Covers:** AC-295.2, AC-295.7
**Goal:** when GitHub refuses to update a ship's branch, the land's local trial merge decides: unsettled paths go back to the build, none means merge, push without force and go on; no output of a ship's land says "rebase is a human decision", while `pr wait --merge` outside a ship and the one-session catch-up keep today's wording.

**Implementation notes:**
- `Mode` gains `ship: bool = False`; `for_spec` returns `replace(CATCH_UP, ship=True, own_spec=…)`, also without a spec (`replace(CATCH_UP, ship=True)`). `CATCH_UP`, `RELEASE`, `REMOTE` unchanged.
- `regenerate(repo, url, watch, rounds, run, mode)` replaces the `own_spec` parameter; update the calls in `settle` (two) and `wait_green`.
- In ship mode: ahead > 0 is not a stop (the merge goes on top, the push carries the commits); a local branch that already contains `origin/<base>` is pushed and `await_head`ed with the design's line; a diverged local/remote branch still stops (paths-free).
- `_human(url, base, why, ship=False)` and the `MAX_REGEN_ROUNDS` stop use `<url> could not be brought up to <base>: <why>` in ship mode; non-ship text stays byte-for-byte.
- `ship.CONFLICT_HINT` becomes `the land could not bring the branch up to main; cplat component ship escalate 'merge failed'`; `ship._land`, `_merge_locked` already use `for_spec`; `_one_session_green` keeps plain `CATCH_UP`.
- Unit tests: refused update + conflicting path → `Unresolvable.paths`; refused update + clean trial → merge commit pushed (no `--force` in the recorded git calls); ahead commits carried; non-ship mode messages unchanged.

**Done when:** the acceptance tests of AC-295.2 and the `pr wait --merge` / one-session parts of AC-295.7 pass, with `tests/cplat/test_171_land.py`, `test_184_land_*.py`, `test_266_*.py` and `test_ship_land_back_to_build.py` still green.

## t2 — The dispatcher's land of a local ship unit goes back to the build

**Files:** scripts/cplat/dispatch_units.py, tests/cplat/test_dispatch_land_ship_unit.py
**Covers:** AC-295.1, AC-295.7
**Goal:** `cplat dispatch land <unit>` for a `kind: ship` unit records the land re-plan like `ship land` and the dispatcher restarts the unit from the build without escalating it.

**Implementation notes:**
- `land_pr(cwd, slug, pr, *, ship_unit=False)`; `land()` passes `ship_unit=unit["kind"] == "ship"`. `dispatch_remote` keeps the default (remote claims unchanged, A1).
- With `ship_unit`: load the worktree's ship state, `mode=land_merge.for_spec(cwd, st["spec"])`; catch in order: one-session (`ship.one_session`) → today's stop; `SpecDiffers` → `merge-failed`; `Unresolvable` with paths → `land_replan.back_to_build(cwd, st, pr, paths)` → `landed: back-to-build`; `LandStop` → `merge-failed` with its reason; anything else as today.
- `land()` writes `landed`/`landed_summary`, returns 3 for `back-to-build`.
- `_observe_land`: `back-to-build` → `Obs("restart-build", reason=summary)`; `advance`: clear the land fields, `status: running`, `restart(..., count=False)`, print `<unit> back to build: …`; no label, hold or escalation.
- Unit tests with a constructed landing ship unit and a fake `prmod.wait`: paths → back-to-build and the exact summary; count 1 → escalated `decision`; remote claim path → `merge-failed` as today.

**Done when:** the acceptance tests of AC-295.1 and the remote-claim and second-conflict parts of AC-295.7 pass, with `tests/cplat/test_178_landing.py`, `test_dispatch_units.py` and `test_dispatch_remote.py` still green.

## t3 — The land re-plan start fixes what it can, else stops once

**Files:** scripts/cplat/land_replan.py, scripts/cplat/buildcmd.py, scripts/cplat/supervisor.py, tests/cplat/test_land_replan_start_295.py
**Covers:** AC-295.3, AC-295.4, AC-295.5
**Goal:** a pending land re-plan starts on another branch, a diverged branch and a dirty tree; anything else stops with cause `decision` and `the land re-plan could not start: <condition>`, and the existing answer path resumes it from the build with count 0.

**Implementation notes:**
- `class CannotStart(PlatformError)`; `start` follows design steps 1-5 (set aside, checkout, diverged merge without force or rebase, `_reopen` and pending-replan errors as `CannotStart`).
- Set-aside with plumbing only (temporary `GIT_INDEX_FILE` copied from the real index, `add -u`, `write-tree`, `commit-tree -p HEAD` with `core.git_identity`, `update-ref refs/cplat/set-aside/<number>-<stamp>`, `reset -q --hard HEAD`); print `SET ASIDE <n> changed files to <ref>`. Never `git stash`.
- Diverged: `merge --no-ff --no-commit origin/<branch>`, clean → `commit -s --no-edit`; conflict → `merge --abort` and `CannotStart` naming the paths and `<branch> and origin/<branch> have diverged`.
- `begin(repo, spec_ref)`: `start`, and on `CannotStart`/`PlatformError` with a ship state → `(4, [_stop(repo, "the land re-plan could not start: …")])`; no ship state → raise the `PlatformError` with that reason.
- `buildcmd` `replan-land` calls `begin`; `supervisor.land_replan_first` calls `begin`, returns `needs you: <STOPPED line>` on exit 4, and keeps one fallback `except PlatformError` that escalates through `units.escalate(repo, reason, "decision")` with the same reason prefix.
- Unit tests: other branch + clean → checked out; diverged clean merge; diverged conflict → STOPPED naming paths; dirty → ref holds the changes, tree clean, nothing pushed; layout error → STOPPED and `dispatch answer` prints the AC-266.6 line with count 0.

**Done when:** the acceptance tests of AC-295.3 to AC-295.5 pass, with `tests/cplat/test_266_*.py`, `test_land_replan_*.py` and `test_dispatch_answer_land.py` still green.

## t4 — Unit `replan` runs the architect unattended

**Files:** scripts/cplat/units.py, scripts/cplat/supervisor.py, scripts/cplat/land_replan.py, scripts/cplat/runs_built.py, plugins/component/references/unit-mode.md, docs/rules/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, tests/cplat/test_units_replan_unit.py
**Covers:** AC-295.6
**Goal:** after the land re-plan starts in a headless or dispatcher run, a `replan` unit session runs build 2.4a (architect in re-plan mode, `replan-commit`), so an unassigned path joins exactly one task, the reopened task is built and the PR block names the path and the task, with no person.

**Implementation notes:**
- `units`: derive an open `replan` unit right after `red-tests` while `land_replan.state == "pending"` with `pre` recorded; `detect` returns `land_replan.commit` once the state is `planned`; the instruction text from the design.
- `supervisor`: after a `replan` checkpoint call `units.prepare(repo, kind, spec)` (as after `plan`), so the reopened task units appear.
- `land_replan.commit_land`: the `land_replans` run entry for assigned paths carries `assigned: {path: task}`.
- `runs_built`: one line `land re-plan: <path> joined <task> (no task listed it)` per assigned path, next to today's line.
- `unit-mode.md`: the `replan` row; keep the prompt total within its baseline (rule 6 of `docs/rules/README.md`: shorten a neighbouring row); add a register entry only if `cplat platform rules check` asks for one.
- Bump the `component` plugin minor in `plugin.json` and `marketplace.json`.
- Unit tests: units file gains and checkpoints `replan`; supervisor runs it before the task units; the PR block line.

**Done when:** the acceptance tests of AC-295.6 pass, plus `devbox run validate` and `cplat platform rules check`.

## t5 — Docs

**Files:** docs/dispatch.md, docs/run-gates.md, docs/auto-merge.md, docs/adr/166-land-conflict-goes-back-to-build.md, docs/specs/266-a-pr-that-conflicts-with-main-goes-back/spec.md, docs/changelog.d/295-re-plan-a-pr-that-conflicts-with-main.changed.md
**Covers:** AC-295.1, AC-295.2, AC-295.6
**Goal:** the reader pages say what a ship's land now does on every conflict with main and what still stops.

**Implementation notes:**
- `docs/dispatch.md`: the dispatcher's land of a ship unit, the `replan` unit, the set-aside ref and the `could not start` stop; `docs/run-gates.md` and `docs/auto-merge.md`: "rebase is a human decision" now only outside a ship's land.
- ADR-166: one Consequences bullet (amended 2026-12-31, spec 295).
- Spec 266: one Changelog line naming AC-295.1 as superseding the stop of the dispatcher's land of a ship unit (A5), no `(replaces …)` marker.
- The changelog fragment per `docs/changelog.d/README.md`.

**Done when:** `devbox run ci` passes (spec check, links, docs checks).
