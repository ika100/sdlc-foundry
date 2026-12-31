---
spec_id: 266-a-pr-that-conflicts-with-main-goes-back
shape: platform
spec_hash: 812fb7bec493
summary: Amendment (#1662) on the shipped land re-plan. The ship's land settles the spec's own spec.md and plan.md; the re-plan takes the gate samples manifest from main and restamps it after the reopened tasks; a path no task lists goes to the architect, who adds it to exactly one task
tasks:
  - id: t1
    title: land_specfiles settles the spec's own spec.md and plan.md from three stages
    files: [scripts/cplat/land_specfiles.py, tests/cplat/test_land_specfiles.py]
    covers: [AC-266.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: gate_restamp checks and restamps the gate samples and commits the manifest
    files: [scripts/cplat/gate_restamp.py, tests/cplat/test_gate_restamp.py]
    covers: [AC-266.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: The re-plan check accepts an unassigned path added to exactly one task; land_pending routes commit and abort
    files: [scripts/cplat/replan.py, tests/cplat/test_replan_land_assign.py]
    covers: [AC-266.2, AC-266.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: The ship's land settles its spec's own files (Mode.own_spec) and stops for a decision on SpecDiffers
    files: [scripts/cplat/land_merge.py, scripts/cplat/ship.py, tests/cplat/test_land_merge_own_spec.py]
    covers: [AC-266.1, AC-266.7, AC-266.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: replan-land classifies the paths (own spec, manifest, task, unassigned), settles without a task, reopens assigned tasks, restamps after them
    files: [scripts/cplat/land_replan.py, scripts/cplat/buildcmd.py, tests/cplat/test_land_replan_unit.py, tests/cplat/test_land_replan_unassigned.py]
    covers: [AC-266.2, AC-266.3, AC-266.4, AC-266.5, AC-266.6, AC-266.8, AC-266.9, AC-266.10]
    parallel_safe: true
    depends_on: [t2, t3, t4]
    done: true
  - id: t6
    title: The re-plan prompts tell the architect to assign unassigned paths; SETTLED and STOPPED from resolved; plugin versions
    files: [plugins/component/references/build-replan.md, plugins/svc/agents/architect.md, docs/rules/plugins/component/references/build-replan.yml, docs/rules/plugins/svc/agents/architect.yml, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-266.2, AC-266.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: ADR-166 consequence, auto-merge guide, changelog fragment
    files: [docs/adr/166-land-conflict-goes-back-to-build.md, docs/auto-merge.md, docs/changelog.d/1662-land-replan-settles-unlisted-files.changed.md]
    covers: [AC-266.8, AC-266.9, AC-266.10]
    parallel_safe: true
    depends_on: []
    done: true
---

The code of plan.v1.md is on `main` (land_replan.py, replan.py, land_merge.py, buildcmd.py, ship.py, units.py, dispatch_answer.py, the prompts). This plan changes only what the amendment needs. Contract: design.md, sections marked **(amended)**. The acceptance tests (`tests/cplat/test_266_*.py`, `support_266.py`) are the testers'. Among them, the AC-266.4 test of a path no task changed becomes the AC-266.10 assignment. No coder edits those files.

## t1 — land_specfiles settles the spec's own spec.md and plan.md from three stages

**Files:** scripts/cplat/land_specfiles.py, tests/cplat/test_land_specfiles.py
**Covers:** AC-266.8
**Goal:** a text-only module, like `land_resolve.py`, that settles a conflict in the shipped spec's `spec.md` and `plan.md` from the base, ours and theirs texts. Main's approved text, this run's status and `done` marks, and the Changelog lines of both sides once each. It raises `Differs` when both sides changed the approved text, or when the plan's `spec_hash` no longer matches the settled criteria. Contract: design.md, `land_specfiles`.

**Implementation notes:**
- No git, no file I/O: the functions take and return strings, so `land_merge` (t4) and its trial merge use them alike.
- `owns(spec_rel, path)`: exact match on `<spec_rel>/spec.md` and `<spec_rel>/plan.md`, False for an empty `spec_rel`.
- `merge_spec`: split each text with `spec.FRONT`. Mask the `status:` line in the front matter, and mask the content of the `## Changelog` section in the body (keep its heading). Compare the masked front matter and the masked body as wholes, by the three-way rule of the contract.
- Changelog: ours' lines, then theirs' lines not in ours, stable-sorted by the `- YYYY-MM-DD` prefix (a line without one keeps its place after the dated lines of its side). No line twice.
- `Differs.criteria`: the AC ids (`spec.AC_LINE`) whose line text differs between ours and theirs. `Differs.what`: the differing `## ` section names, or `front matter`.
- `merge_plan`: compare `yaml.safe_load` of each front matter with `done` dropped from every task, plus the prose after the front matter. When theirs wins, apply ours' `done` per task id with `spec._set_done_in_text` / `land_replan._clear_done_in_text`. Import `land_replan` inside the function, because `land_replan` imports `land_merge`.
- `check_hash(ours_spec, merged_spec, merged_plan)`: the hash as `spec.Spec.ac_hash` computes it, from the text. The plan's hash is read with the `spec_hash:` regex of `spec.plan_hash`, so an all-digit hash stays a string.
- A missing stage (empty string for an added or deleted file) raises `Differs`.
- The module docstring says this settles regions, never hunks or markers, and that a `Differs` is a person's decision.
- Unit tests:
  - main changed the Assumptions while the branch changed the status and the Changelog → main's Assumptions, ours' status, both Changelog lines once;
  - both changed AC-x.2 → `Differs` naming `AC-x.2`;
  - plan with main's prose change and ours' `done` marks;
  - plan changed on both sides → `Differs`;
  - hash guard;
  - flow-style and block-style plans.

**Done when:** the new unit tests pass and `cplat quiet quality` is green for the module.

## t2 — gate_restamp checks and restamps the gate samples and commits the manifest

**Files:** scripts/cplat/gate_restamp.py, tests/cplat/test_gate_restamp.py
**Covers:** AC-266.9
**Goal:** one call that brings the gate samples manifest in line with the branch's workflow after main's manifest was taken. It does nothing when the samples already match, restamps with a recorded reason when they do not, and reports a refusal without committing, because that refusal means a real capture is needed. Contract: design.md, `gate_restamp`.

**Implementation notes:**
- `applies(repo)`: `repo / MANIFEST` and `repo / SCRIPT` are files. In a component repo both are missing, so callers skip the restamp.
- Run the script as `[sys.executable, str(repo / SCRIPT), …]` with `cwd=repo` through `core.run(check=False)`. The script finds its root from its own path, and cplat's interpreter has PyYAML.
- `check` exit 0 → the "no restamp needed" line. Otherwise `restamp --since <since> --reason <reason>`: exit 0 → `git add` and `git commit -s -m … -- MANIFEST` with `core.git_identity(repo)`; exit 1 → `(False, stderr lines)`; any other exit → `PlatformError` with the last line.
- Unit tests, in a `tmp_path` git repo holding a copy of `scripts/gate-samples.py`, a workflow at its `WORKFLOW` path and a manifest:
  - matching samples → nothing committed;
  - a workflow change outside scan lines → one signed-off commit touching only the manifest, with `restamped_reason` set;
  - a change to a `trivy` line → `False`, nothing committed;
  - `applies` false without the script.

**Done when:** the new unit tests pass.

## t3 — The re-plan check accepts an unassigned path added to exactly one task; land_pending routes commit and abort

**Files:** scripts/cplat/replan.py, tests/cplat/test_replan_land_assign.py
**Covers:** AC-266.2, AC-266.10
**Goal:** `replan-commit`'s check lets the architect add each path of `land_replan.unassigned` to the `files` of exactly one task, done or not, and refuses everything else as before. A land re-plan whose only open items are unassigned paths (no pending task entry) is still a land re-plan for `check_amended`, `commit` and `abort`. Contract: design.md, `replan (amended)`.

**Implementation notes:**
- `land_pending(repo, spec_id)`: `is_land(pending(repo, spec_id))`, or the ship state's `land_replan` (read through `land_replan.current`, imported inside the function, as `commit` already does) with `state == "pending"`, a `pre`, and the ship state's `spec == spec_id`.
- `check_amended`: the "nothing to re-plan" early return only when `land_pending` is false. Compute `unassigned` once.
- Exactly-one rule over non-gitops tasks of the new plan, with the two error texts of the contract.
- Done task at HEAD: when `set(new files) ⊇ set(old files)` and the added ones are all unassigned, compare the two task dicts without `files` and `done`. Equal → accepted (skip the `is done and changed` error). Otherwise the error as today.
- `commit()` and `abort()`: `land = land_pending(repo, sp.id)` instead of `is_land(pend)`. `commit()` without pending entries must no longer raise "nothing to re-plan" while `land_pending` holds.
- Build-kind behaviour stays byte for byte as today; `tests/cplat/test_replan.py` passes unchanged.
- Unit tests (real git repo with a committed plan and a ship state holding `land_replan.unassigned`):
  - a done task gaining the path is accepted;
  - the path in no task, and in two tasks, is refused with the exact texts;
  - a done task gaining another file is refused;
  - `land_pending` true with no pending entry.

**Done when:** the new unit tests, `tests/cplat/test_replan.py` and `tests/cplat/test_land_replan_unit.py::test_the_check_*` pass.

## t4 — The ship's land settles its spec's own files (Mode.own_spec) and stops for a decision on SpecDiffers

**Files:** scripts/cplat/land_merge.py, scripts/cplat/ship.py, tests/cplat/test_land_merge_own_spec.py
**Covers:** AC-266.1, AC-266.7, AC-266.8
**Goal:** a ship's land whose PR conflicts with main in its own `spec.md` or `plan.md` merges main, settles them through `land_specfiles`, pushes and lands with no re-plan. Both sides changing the approved text, or the hash guard, stop with cause `decision`, naming the criteria. Paths that still go back to the build are exactly the ones nothing settles (AC-266.1). `cplat pr wait --merge` and `dispatch land` pass no spec folder and keep their stops (AC-266.7). Contract: design.md, `land_merge` and `ship land` (amended).

**Implementation notes:**
- `Mode` gains `own_spec: str = ""`. Add `for_spec(repo, spec_ref)`: `dataclasses.replace(CATCH_UP, own_spec=str(spec.find(repo, ref).dir.relative_to(repo)))`, or `CATCH_UP` when the ref is empty or not found.
- `SpecDiffers(Unresolvable)` with `paths=()`, `spec`, `criteria`, `what`, and the three message forms of the contract.
- Thread `own_spec`:
  - `wait_green` and `settle` pass `own_spec=mode.own_spec` to `regenerate`;
  - `regenerate` passes it to `_merge_base`;
  - `merge_base_into` and `unsettled_paths` take `own_spec=""`.
- `_merge_base`: settle owned unmerged paths after `take_theirs`/`keep_ours`, then run `check_hash`, as the contract says. Exclude them from `others`, map `land_specfiles.Differs` to `SpecDiffers`, and add the `settled …` line. Leave the `except BaseException: _abort` path as it is.
- `unsettled_paths`: drop owned paths from the result and run the same settlement on their stages inside the `try`, so a `SpecDiffers` surfaces after the `finally` abort.
- `ship.py`: `_land` and `_merge_locked` use `mode = land_merge.for_spec(repo, st.get("spec"))` wherever they passed `land_merge.CATCH_UP` (`wait_green`, `settle`, `record_land`). `record_land` reads only `mode.name`, so the record is unchanged.
- `ship.land()`: `except land_merge.SpecDiffers` before `except land_merge.Unresolvable` → `escalate(..., "decision", questions=[…])` and `raise LandStopped(str(e))`. `land_replan` is left untouched, so an answer resumes at `land`.
- Update the module docstring of `land_merge` (`own_spec`, `SpecDiffers`).
- Unit tests (real repos as in `tests/cplat/test_land_merge_take_theirs.py`):
  - `merge_base_into(own_spec=…)` with a status and Changelog conflict merges and leaves no marker;
  - both sides changed a criterion → `SpecDiffers`, merge aborted, HEAD unchanged;
  - `unsettled_paths` drops the own files and raises `SpecDiffers`;
  - with `own_spec=""` the same conflict is an `Unresolvable` naming spec.md;
  - `ship.land` with `settle` raising `SpecDiffers` → exit 1, `STOPPED:`, cause `decision`, phase `land`.

**Done when:** the new unit tests pass, together with `tests/cplat/test_land_merge_unit.py`, `test_land_merge_take_theirs.py`, `test_171_land.py`, `test_184_land_adr.py`, `test_184_land_rules.py` and `test_ship_land_back_to_build.py`, and the acceptance tests of AC-266.8 that drive the land and of AC-266.1 and AC-266.7.

## t5 — replan-land classifies the paths (own spec, manifest, task, unassigned), settles without a task, reopens assigned tasks, restamps after them

**Files:** scripts/cplat/land_replan.py, scripts/cplat/buildcmd.py, tests/cplat/test_land_replan_unit.py, tests/cplat/test_land_replan_unassigned.py
**Covers:** AC-266.2, AC-266.3, AC-266.4, AC-266.5, AC-266.6, AC-266.8, AC-266.9, AC-266.10
**Goal:** the land re-plan no longer stops on a path no task lists. The spec's own files are settled (AC-266.8) and the gate samples manifest is taken from main (AC-266.9). Paths without an owner go to the architect with the branch's change (AC-266.10). A conflict that reopens no task is settled at once without counting as a re-plan (AC-266.5). A pre-amendment stop whose recorded paths include spec.md re-plans cleanly after an answer (AC-266.6). Contract: design.md, `replan-land`, `state`, `replan-commit`, `replan-abort`, `resolved` (amended).

**Implementation notes:**
- `start`: steps 2–5 of the amended contract. `own_spec` is the spec's folder relative to the repo, passed to `unsettled_paths`, and the recorded paths are filtered through `land_specfiles.owns` (t1). A `SpecDiffers` → `_stop(str(e))`, exit 4. The A9 history lookup stays as it is. The `_stop("no task of the plan changed …")` call is removed.
- The "only `theirs`" branch: `merge_base_into(…, take_theirs=theirs, own_spec=…)`, then `gate_restamp.restamp(repo, base, reason)` when the manifest is in `theirs`. On any failure: `git reset -q --hard <pre>`, then `_stop`, exit 4. On success: the `SETTLED:` line, `phase = "land"`, `land_replan = {"count": count}`.
- Store `unassigned` and `theirs` in `land_replan`. Print the `UNASSIGNED` and `TAKEN FROM MAIN` lines. Write the run event only when `tasks` is non-empty.
- `commit_land`:
  - Find the assigned tasks (holders of unassigned paths in the working plan) and remove their `done` with `_clear_done_in_text` before staging plan.md.
  - Add their pending entries and trailers; union `tasks`; add the second run event.
  - `take_theirs` = all `paths`, plus `own_spec`. Catch `land_merge.SpecDiffers` with the other merge failures (→ `_fail`).
  - Set `restamp = base` when the manifest is in `theirs`.
  - `pend` may be empty on entry.
- `abort`: the reason forms of the contract (unassigned paths named, no-task wording).
- `after_task(repo, sp) -> tuple[int, list[str]]` (new): the restamp check of `resolved` (contract).
- `buildcmd.py`:
  - `state` prints the `unassigned:` block, with the diff of `git diff <merge-base(pre, base)> <pre> -- <path>` cut at 80 lines, and adds the JSON `unassigned` list;
  - `replan-commit` routes on `replan.land_pending` (t3);
  - `resolved` prints `land_replan.after_task` lines and returns its code;
  - the module docstring names the exit codes of `resolved` (0, 4).
- `tests/cplat/test_land_replan_unit.py`: `test_a_path_whose_newest_commit_names_no_task_is_a_blocker` and `test_a_message_that_names_two_tasks_names_none` now assert `UNASSIGNED <path>` and an unchanged HEAD instead of a stop.
- New unit tests (`tests/cplat/test_land_replan_unassigned.py`):
  - the manifest only → `SETTLED:`, count unchanged, phase `land`, restamp commit;
  - unassigned path → `state` shows its diff;
  - architect adds it to a done task → `replan-commit` reopens that task (no `done` in the committed plan, trailer present);
  - the restamp in the last `resolved`, and its refusal → `STOPPED:`, exit 4;
  - recorded paths holding spec.md are dropped.

**Done when:** the acceptance tests of AC-266.2, AC-266.4, AC-266.9 and AC-266.10, the AC-266.3 tests that drive `replan-land`/`replan-commit`, the AC-266.8 tests that drive the re-plan, and the AC-266.5/AC-266.6 tests pass. The new and updated unit tests, `tests/cplat/test_units_land_replan.py` and `tests/cplat/test_dispatch_answer_land.py` pass too.

## t6 — The re-plan prompts tell the architect to assign unassigned paths; SETTLED and STOPPED from resolved; plugin versions

**Files:** plugins/component/references/build-replan.md, plugins/svc/agents/architect.md, docs/rules/plugins/component/references/build-replan.yml, docs/rules/plugins/svc/agents/architect.yml, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-266.2, AC-266.10
**Goal:** the orchestrator and the architect act on the new outputs without asking the person. Contract: design.md, Flow and Decisions (the architect prompt).
- The architect adds each `unassigned:` path of the state output to the `files` of exactly one task, done or not, because cplat reopens that task.
- A path no task fits is the architect's BLOCKER.
- `SETTLED` leads to `cplat component ship land`, as `NOTHING TO RE-PLAN` does.
- A `STOPPED:` from `cplat component build resolved` stops the run.

**Implementation notes:**
- `build-replan.md`, step 1 of "Re-plan after a conflict": the quoted architect instruction adds the `unassigned:` rule with its reason. "Re-plan after a land conflict", step 1: `NOTHING TO RE-PLAN` or `SETTLED` → `cplat component ship land`; `STOPPED:` also from `replan-commit`, `replan-abort` and `resolved`.
- `architect.md`, "Re-plan mode": the first bullet keeps "tasks that are not `done`" for every other change. A new sentence covers an `unassigned:` path joining exactly one task (done or not, because cplat reopens it), with a path no task fits as a BLOCKER. No `only when`/`unless` (rule 2).
- Each new or changed rule sentence carries its reason and a register entry: `build-replan.yml` R3 text updated if its sentence changes, plus a new entry; `architect.yml` a new `R10`. Use `class: practice` and `source: spec 266 (#1662)`.
- Rule 6: the changed prompt files may not grow in total bytes. Trim wording in the same two files (for example the "You get the pending conflicts (task, colliding task, paths)" sentence of `architect.md`, and the step wording of `build-replan.md`). If they cannot stay within it, stop and report, because raising the baseline needs the two benchmarks and `cplat platform rules rebaseline`.
- Bump `component` and `svc` minor in their `plugin.json` and in `.claude-plugin/marketplace.json`, read from both files at the time of the change.
- `tests/cplat/test_build_replan_docs.py` stays as it is (structure only); no sentence is pinned.

**Done when:** `cplat platform rules check`, `devbox run validate` and `tests/cplat/test_build_replan_docs.py` pass.

## t7 — ADR-166 consequence, auto-merge guide, changelog fragment

**Files:** docs/adr/166-land-conflict-goes-back-to-build.md, docs/auto-merge.md, docs/changelog.d/1662-land-replan-settles-unlisted-files.changed.md
**Covers:** AC-266.8, AC-266.9, AC-266.10
**Goal:** the refined decision is visible where people read it. Contract: design.md, Decisions (amended).

**Implementation notes:**
- ADR-166, Consequences: one bullet, "Amended 2026-12-23 (spec 266, #1662)".
  - A ship's land settles its spec's own spec.md/plan.md, with main's approved text, this run's status and done marks, and both Changelogs; both sides changing the approved text is a person's decision.
  - The re-plan takes the gate samples manifest from main and restamps it after the reopened tasks.
  - A path no task lists goes to the architect, who adds it to exactly one task.
  - The rest of the ADR stays as it is.
- `docs/auto-merge.md` item 2: one sentence after the ADR-166 link that says the same in user terms.
- Fragment `docs/changelog.d/1662-land-replan-settles-unlisted-files.changed.md`, in the format of `docs/changelog.d/README.md`:
  - a bold summary ending in `(#1662).`;
  - what was wrong: a land re-plan stopped on spec.md, plan.md, the gate manifest or a file no task lists;
  - what happens now;
  - "Update the plugins (`/plugin marketplace update`)".

**Done when:** `cplat platform pr-check` reports no fragment problem, and `scripts/check-links.py` and `scripts/check-docs.py` pass.
