---
spec_id: 266-a-pr-that-conflicts-with-main-goes-back
shape: platform
spec_hash: 85aa248f4102
summary: A ship's land that conflicts with main in a hand-written file goes back to the build, re-plans the tasks that touch the paths on top of main, rebuilds, verifies and lands again; a dispatcher answer to such a stop does the same
tasks:
  - id: t1
    title: land_merge names the unsettled paths, takes main's version of listed paths, tries a merge
    files: [scripts/cplat/land_merge.py, tests/cplat/test_land_merge_take_theirs.py]
    covers: [AC-266.1, AC-266.3, AC-266.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The land re-plan (land_replan.py) on the build's re-plan, and cplat component build replan-land
    files: [scripts/cplat/land_replan.py, scripts/cplat/replan.py, scripts/cplat/buildcmd.py, scripts/cplat/cplat.py, tests/cplat/test_land_replan_unit.py, tests/cplat/test_replan.py]
    covers: [AC-266.2, AC-266.3, AC-266.4]
    parallel_safe: false
    depends_on: [t1]
    done: true
  - id: t3
    title: ship land goes back to build (exit 3) or stops after one land re-plan; the PR block names it
    files: [scripts/cplat/ship.py, scripts/cplat/runs_built.py, tests/cplat/test_ship_land_back_to_build.py]
    covers: [AC-266.1, AC-266.3, AC-266.5, AC-266.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: Units reopen re-planned tasks and verification; the land unit may stop after going back to build
    files: [scripts/cplat/units.py, tests/cplat/test_units_land_replan.py]
    covers: [AC-266.3, AC-266.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: cplat dispatch answer sends a land-conflict stop back to the build
    files: [scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_land.py]
    covers: [AC-266.6, AC-266.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t6
    title: Ship, build and unit prompts follow back to build and the land re-plan; plugin version
    files: [plugins/component/commands/ship.md, plugins/component/commands/build.md, plugins/component/references/build-replan.md, plugins/component/references/unit-mode.md, docs/rules/plugins/component/commands/ship.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/references/build-replan.yml, docs/rules/plugins/component/references/unit-mode.yml, tests/cplat/test_build_replan_docs.py, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-266.2, AC-266.3]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t7
    title: ADR, guides, supersession lines in specs 171 and 184, changelog fragment
    files: [docs/adr/README.md, docs/adr/089-every-merge-into-main-holds-the-repo-merge-lock.md, docs/adr/092-a-land-settles-what-has-an-obvious-answer.md, docs/auto-merge.md, docs/unattended-delivery.md, docs/specs/171-unattended-runs-settle-their-own-small/spec.md, docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md, docs/changelog.d/266-land-conflict-goes-back-to-build.changed.md]
    covers: [AC-266.1, AC-266.7]
    parallel_safe: true
    depends_on: []
    done: true
---

## t1 — land_merge names the unsettled paths, takes main's version of listed paths, tries a merge

**Files:** scripts/cplat/land_merge.py, tests/cplat/test_land_merge_take_theirs.py
**Covers:** AC-266.1, AC-266.3, AC-266.7
**Goal:** the land's merge tells its callers which paths no resolution settles, and two new abilities serve the land re-plan: taking `origin/main`'s version of listed paths during a merge, and a trial merge that only reports. Contract: design.md, `land_merge`.

**Implementation notes:**
- `Unresolvable.__init__(self, message, hint=None, paths=())` stores `self.paths = tuple(paths)`. Every existing raise keeps its message and hint, so `pr.py`, `spec_land_join.py` and the spec 171/184 tests are unchanged.
- In `_merge_base`, pass `paths=others` for the hand-written conflict, `paths=(p,)` for a generated file `_regenerate_file` refuses and for a `land_resolve.Refused`, and the unmerged `land_resolve.RULES_DIR` paths for the failing rule-register check. `_human(...)` and the regeneration-rounds stop keep `paths=()`.
- `merge_base_into(..., take_theirs=())` passes it to `_merge_base`. After `git merge --no-commit`, and before `keep_ours`, each listed path gets `git checkout <base_ref> -- <p>` when `git cat-file -e <base_ref>:<p>` succeeds, else `git rm -q --ignore-unmatch -- <p>`, then `git add -A -- <p>`. Unmerged paths are computed after that. The first output line names the paths taken from the base.
- `unsettled_paths(repo, base_ref, run) -> list[str]`: `git merge --no-ff --no-commit <base_ref>`, unmerged paths not in `GENERATED` and not `land_resolve.handles(p)`, then always `git merge --abort` (in a `finally`). It returns `[]` when the branch already contains `base_ref` or the merge is clean. It refuses with `PlatformError` on a dirty tree.
- The module docstring names `take_theirs` and `unsettled_paths`, and says the re-plan, not this module, decides what a conflict means.
- Unit tests (`tests/cplat/test_land_merge_take_theirs.py`, real git repos in `tmp_path` as `test_land_merge_unit.py` does): `paths` on the hand-written and refused cases; `take_theirs` with a modified and with a deleted path; `unsettled_paths` leaves HEAD, index and `MERGE_HEAD` as before.

**Done when:** the acceptance tests of AC-266.1 and AC-266.7 that exercise `land_merge` pass, `tests/cplat/test_land_merge_unit.py`, `test_171_land.py`, `test_184_land_adr.py` and `test_184_land_rules.py` pass unchanged, and the new unit tests pass.

## t2 — The land re-plan (land_replan.py) on the build's re-plan, and cplat component build replan-land

**Files:** scripts/cplat/land_replan.py, scripts/cplat/replan.py, scripts/cplat/buildcmd.py, scripts/cplat/cplat.py, tests/cplat/test_land_replan_unit.py, tests/cplat/test_replan.py
**Covers:** AC-266.2, AC-266.3, AC-266.4
**Goal:** a ship whose state holds a pending `land_replan` is re-planned by the build's own machinery. The tasks touching the conflicting paths are reopened, the architect's plan is checked, and only an accepted re-plan commits the plan, sets the spec back to `building` and merges `origin/main` with main's version of those paths. Every failure leaves the branch as it was and escalates `decision`. Contract: design.md, `replan-land`, `replan-commit`, `replan-abort`, `build state`, `replan.history`.

**Implementation notes:**
- `land_replan.py` (new, a library like `replan.py`): `back_to_build(repo, st, pr, paths) -> str` (AC-266.1 record, phase `build`, the `back to build:` line; with `count >= 1` it escalates `decision` with the AC-266.5 reason and raises `LandStop(reason)`), `start(repo, spec_ref) -> (code, lines)`, `commit_land(repo, sp, pend, sha) -> (code, lines)` (steps 1, 3–5 of design `commit`), `abort(repo, spec_ref, reason) -> line`, `is_land_stop(state, mergeable) -> bool`, `reopen_stop(state) -> dict`. Ship state goes through `ship.load_state`/`save_state`, escalation through `ship.escalate(..., "decision", questions=[...])`.
- `start`: the preconditions, then fetch and `--ff-only` follow. Paths are `land_merge.unsettled_paths(repo, "origin/main", run)` ∪ the recorded paths still unmerged. Tasks are mapped by the A9 rule: newest first-parent commit, with a `merge(<task>):` subject or exactly one task id in the message (the regex of `buildcmd._partner` (c)). Then the `count`, the pending entries via `replan.set_pending`, and `done` removed from those tasks in the working tree's `plan.md`, by a line edit inside the YAML front matter that leaves every other byte as it was.
- Spec status: `specmod.load`/`save` with `status: building` and `specmod.add_changelog(body, "back to building: re-plan after a land conflict (spec 266)")`, then `specmod.write_index(repo)`. `TRANSITIONS` stays unchanged.
- The merge step uses `land_merge.merge_base_into(repo, base, run, label=<branch>, take_theirs=tuple(paths))`. The marker scan runs over `git diff --name-only <pre>..HEAD` (text files only). On any failure: `git reset -q --hard <pre>`, `replan.clear_pending`, `abort`.
- `replan.py`:
  - `_TRAILER` takes the optional `base=`.
  - `history()` adds `kind` from a `Replan-Kind: land` trailer, and `decide()` uses only `kind == "build"` entries.
  - `check_amended()` strips `done` from the HEAD version of tasks with a pending `kind: land` entry, and errors `task <t>: done must stay removed` when the new version carries it.
  - `commit()` and `abort()` delegate to `land_replan` when any pending entry has `kind == "land"`.
  - Build-kind behaviour stays byte for byte as today.
- `buildcmd.py`: a `replan-land` subparser (`--repo`, `spec`) prints the `land_replan.start` lines and returns its exit code (0, 1, 4). `replan-commit` and `replan-abort` print the land lines and return 4 / 0 as in the contract. `state` and `schedule` gain the additive fields and the `land re-plan:` line.
- `cplat.py`: add `replan-land` to the `cplat component build` line of the module docstring.
- Unit tests in `tests/cplat/test_land_replan_unit.py`: A9 mapping (file owner, last-commit owner, BLOCKER), the `done` edit, the check accepting and refusing, `replan-commit` resetting the branch on a new conflict, `decide` ignoring land commits. Extend `tests/cplat/test_replan.py` only where the trailer parsing gained the `base=` field.

**Done when:** the acceptance tests of AC-266.2 and AC-266.4 pass, together with the AC-266.3 tests that drive `replan-land`/`replan-commit` (reopened tasks, merge of main, no conflict markers). `tests/cplat/test_replan.py` and the new unit tests pass.

## t3 — ship land goes back to build (exit 3) or stops after one land re-plan; the PR block names it

**Files:** scripts/cplat/ship.py, scripts/cplat/runs_built.py, tests/cplat/test_ship_land_back_to_build.py
**Covers:** AC-266.1, AC-266.3, AC-266.5, AC-266.7
**Goal:** `cplat component ship land` sends a hand-written conflict with main back to the build without escalating (exit 3, one `back to build:` line). It stops with cause `decision` when one land re-plan was already made, and keeps every other stop as it is. The PR's "How this was built" block names the land re-plan. Contract: design.md, `ship land`, run record.

**Implementation notes:**
- `_merge_locked`: re-raise `land_merge.Unresolvable` unchanged instead of wrapping it, so `land()` handles both the whole-lock and the inner path.
- `land()`: on `land_merge.Unresolvable` with `e.paths`, it calls `land_replan.back_to_build(repo, load_state(repo), pr, list(e.paths))` and raises `BackToBuild(lines)`. On `land_replan.LandStop` (already escalated) it raises `LandStopped(reason)`. Without paths it raises the existing `PlatformError(str(e), hint=CONFLICT_HINT)`.
- `main` (`land`): `BackToBuild` → print its lines, return 3; `LandStopped` → print `STOPPED: <reason>`, return 1, with no second escalation. Both are caught outside the lock context, so the lock is released and `record_land` (in `finally`) has run.
- `describe(st, ...)`: one line `  land re-plan: <state> (<paths>)` when `land_replan.state` is set, so `ship start` and `ship status` show it to the session that resumes.
- `_built_block`: write the section when `rec.get("approved_test_diffs") or rec.get("land_replans")`.
- `runs_built.collect`: for each item of `rec.get("land_replans")` (a list of dicts) add the hand-back `land re-plan: <pr> conflicts with main in <paths>; reopened <tasks>`.
- Unit tests in `tests/cplat/test_ship_land_back_to_build.py`, with `land_merge.settle` replaced to raise `Unresolvable(paths=...)`:
  - exit 3 and the exact line, state phase `build`, no `escalated`;
  - the second time `STOPPED:` and exit 1;
  - a path-less `Unresolvable` keeps the hint;
  - the block line from a record with `land_replans`.

**Done when:** the acceptance tests of AC-266.1 and AC-266.5 pass, together with the AC-266.3 tests on the PR block and the AC-266.7 guard on `pr wait --merge`. `tests/cplat/test_171_land.py` and `tests/cplat/test_runs_built_133.py` pass, and the new unit tests pass.

## t4 — Units reopen re-planned tasks and verification; the land unit may stop after going back to build

**Files:** scripts/cplat/units.py, tests/cplat/test_units_land_replan.py
**Covers:** AC-266.3, AC-266.6
**Goal:** in unit mode (headless and dispatcher runs), the units after a land re-plan run again. A done task unit whose task the committed plan no longer marks done reopens, and so does `verification` on a spec that is no longer `done` with a passing verification.md. The `land` unit session that went back to build may stop instead of being held. Contract: design.md, Units.

**Implementation notes:**
- `prepare`: in the validity loop (`u["status"] == "done" and not skip_validity`), after the ancestor check, set `ok = ok and all(_finished(sp, t) for t in tasks_of(u["id"]))` for task units, and `ok = ok and _verified(repo, spec_id, head, sp)` for `verification`.
- `gate`: after reading `st`, when `unit == "land"` and `st.get("phase") == "build"` and `st.get("land_replan")`, return None.
- Read `land_replan` only as data (no import of `land_replan.py`), so this task does not wait for t2.
- Unit tests (`tests/cplat/test_units_land_replan.py`, real git repo fixtures as in `test_units_131.py`):
  - a done `task:t2` with `done` removed in the committed plan reopens;
  - `verification` reopens when the committed status is `building`;
  - the land unit's gate lets the session stop in phase `build` with a `land_replan`;
  - a run without `land_replan` behaves as before.

**Done when:** the acceptance tests of AC-266.6 and AC-266.3 that run in unit mode pass. `tests/cplat/test_units_131.py`, `tests/cplat/test_167_units.py` and `tests/cplat/test_ship_units_131.py` pass, and the new unit tests pass.

## t5 — cplat dispatch answer sends a land-conflict stop back to the build

**Files:** scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_land.py
**Covers:** AC-266.6, AC-266.7
**Goal:** a person answers a dispatcher unit that stopped at landing because its PR conflicts with main, including stops recorded before this spec. The answer is recorded as today. The ship state goes to phase `build` with a pending land re-plan whose count starts at 0, and the output says `answered: spec <n>; it goes on from build (re-plan after a land conflict)`. No person edits a state file. Contract: design.md, `cplat dispatch answer`.

**Implementation notes:**
- `_stop_state` returns the path with the document (`(path, doc)`); callers that only read keep working through a small wrapper.
- In `_answer_spec`, in the branch that resumes the item: when the state is in phase `land` with a PR, read `mergeable` with `du.gh(["pr", "view", pr, "--json", "mergeable"], cwd=worktree)`, then call `land_replan.is_land_stop(state, mergeable)`.
- When it holds:
  - Move an archived state back in place (`ship.revive_escalated(worktree, spec_id)` when the live file is missing).
  - Write `land_replan.reopen_stop(state)` (phase `build`, `land_replan` count 0, state pending, `pr`, recorded paths) with `ship.save_state(worktree, st)`. Keep `escalated`, so the resumed run starts as a resume (spec 087).
  - Print the build line instead of `it goes on from <phase>`.
- Every other stop, and the `back to approval` and `answered k of n` branches, stay unchanged (AC-266.7).
- Unit tests (`tests/cplat/test_dispatch_answer_land.py`, the seams of `test_193_answer.py`):
  - a live and an archived land stop, each with a pre-spec free-text reason;
  - after the answer, `land_replan.count` is 0 and the phase is `build`;
  - a non-land stop keeps its phase line.

**Done when:** the acceptance tests of AC-266.6 and the AC-266.7 dispatcher guard pass. `tests/cplat/test_193_answer.py` and `tests/cplat/test_dispatch_answer_keeps_approval.py` pass, and the new unit tests pass.

## t6 — Ship, build and unit prompts follow back to build and the land re-plan; plugin version

**Files:** plugins/component/commands/ship.md, plugins/component/commands/build.md, plugins/component/references/build-replan.md, plugins/component/references/unit-mode.md, docs/rules/plugins/component/commands/ship.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/references/build-replan.yml, docs/rules/plugins/component/references/unit-mode.yml, tests/cplat/test_build_replan_docs.py, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-266.2, AC-266.3
**Goal:** the orchestrators act on the new outputs without asking. `ship land` exit 3 (`back to build:`) leads to Phase build. The build runs the land re-plan before Phase 2 (`replan-land`, the architect in re-plan mode, `replan-commit`/`replan-abort`), then Phases 2–6 again, then `pr` and `land`. A `land` unit runs the land re-plan and stops. Contract: design.md, Flow.

**Implementation notes:**
- `ship.md`, Phase land: one bullet, `back to build:` (exit 3) → Phase build, whose 2.4a starts with the land re-plan. Phase plan's "a merge-conflict re-plan (build.md 2.4a) is the exception" already covers the land re-plan, so it needs no new sentence.
- `build.md` 2.4a: add "a `land re-plan: pending` line of `cplat component build schedule`" to its trigger. The steps stay in `build-replan.md`.
- `build-replan.md`: a new section "Re-plan after a land conflict".
  - It starts with `cplat component build replan-land <id>`: `NOTHING TO RE-PLAN` → `cplat component ship land`; `STOPPED:` → print it and stop, because cplat already escalated.
  - Then steps 1–4 of the existing re-plan, with the pending conflicts `with main`. A `STOPPED:` from `replan-commit` or `replan-abort` is handled the same way.
  - Then Phases 2–6 run again, because the spec is back in `building` and main changed under every task.
  - The coder reference for a `kind: land` task is `git diff <base>...<branch> -- <paths>`.
- `unit-mode.md`, `land` row: after `back to build:`, run the land re-plan (`build-replan.md`) and stop.
- Each new or changed rule sentence carries its reason and an entry in the prompt's register file (`docs/rules/README.md`, Add a rule). The changed files must not grow in total bytes (rule 6): trim wording in the same files. If the four files cannot stay within it, stop and report, because raising the baseline needs the two benchmarks and `cplat platform rules rebaseline`.
- `tests/cplat/test_build_replan_docs.py`: structure checks only (`tests/cplat/structure.py`): `build-replan.md` points to `cplat component build replan-land`, and `ship.md` points to `build.md`.
- Bump `component` minor in `plugins/component/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, read from both files at the time of the change.
- `cplat platform rules check` must pass (it resolves `cplat component build replan-land`, which t2 adds).

**Done when:** `cplat platform rules check`, `devbox run validate` and `tests/cplat/test_build_replan_docs.py` pass, and so do the AC-266.2/AC-266.3 acceptance tests that check the prompts' structure.

## t7 — ADR, guides, supersession lines in specs 171 and 184, changelog fragment

**Files:** docs/adr/README.md, docs/adr/089-every-merge-into-main-holds-the-repo-merge-lock.md, docs/adr/092-a-land-settles-what-has-an-obvious-answer.md, docs/auto-merge.md, docs/unattended-delivery.md, docs/specs/171-unattended-runs-settle-their-own-small/spec.md, docs/specs/184-parallel-ships-do-not-stop-each-other/spec.md, docs/changelog.d/266-land-conflict-goes-back-to-build.changed.md
**Covers:** AC-266.1, AC-266.7
**Goal:** the decision and its supersession are visible where people read them. A new ADR amends ADR-089 and ADR-092 rule 4 for a ship's land. The guides say that a ship's land sends a hand-written conflict back to the build, and that `cplat pr wait --merge` still stops. Specs 171 and 184 name AC-266.1 in their Changelog. A changelog fragment records the change. Contract: design.md, Decisions.

**Implementation notes:**
- Create the ADR with `cplat adr add land-conflict-goes-back-to-build --decision "A ship's land sends a conflict in a hand-written file back to the build for a re-plan of the tasks that touch it; no conflict is ever resolved by hand"`. Never number it by hand, because other branches may hold the next number. The command writes the new `docs/adr/<n>-land-conflict-goes-back-to-build.md` and the `docs/adr/README.md` row. Fill in its MADR sections:
  - context: specs 247, 255 and 257 stuck at landing;
  - the decision;
  - the option rejected in A2: revert the tasks' commits, then merge;
  - consequences: at most one land re-plan per run (A5), and `pr wait --merge` unchanged.
- ADR-089 and ADR-092: one line each, "Amended by ADR-<n> for a ship's land (spec 266)". The rest of each text stays as it is.
- `docs/auto-merge.md` item 2 and `docs/unattended-delivery.md` ("Everything else is a person's decision"): a ship's land goes back to the build (one re-plan per run), and `cplat pr wait --merge` outside a ship still stops with "rebase is a human decision".
- Specs 171 and 184: one Changelog line each, `- 2026-12-22 the stop clause of AC-171.6 (AC-184.7) is superseded for a ship's land by AC-266.1 (spec 266)`. No criterion line changes, so their hash stays.
- Fragment `docs/changelog.d/266-land-conflict-goes-back-to-build.changed.md`, in the format and reference rule of `docs/changelog.d/README.md`: the bold summary, what was wrong (a spec stuck at landing), what happens now, and "Update the plugins (`/plugin marketplace update`)".

**Done when:** `cplat platform pr-check` reports no fragment problem, `scripts/check-links.py` and `scripts/check-docs.py` pass, and `cplat spec check` passes for specs 171 and 184.
