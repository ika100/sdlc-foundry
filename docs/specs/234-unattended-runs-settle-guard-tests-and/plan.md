---
spec_id: 234-unattended-runs-settle-guard-tests-and
shape: platform
spec_hash: cd5062bb1893
summary: Guard criteria pass at red time, a missing dependency gets one dependency task, and headless records carry their child's cause without noise
tasks:
  - id: t1
    title: Guard marker and the guard judgement of the red check
    files: [scripts/cplat/spec.py, scripts/cplat/red_guard.py, scripts/cplat/red_scope.py, scripts/cplat/quiet_red.py]
    covers: [AC-234.1, AC-234.2]
    parallel_safe: false
    depends_on: []
    done: true
  - id: t2
    title: Red check names a missing package, fixture or executable
    files: [scripts/cplat/test_progress/cplat_red_check.py, scripts/cplat/quiet_red.py, scripts/cplat/red_scope.py]
    covers: [AC-234.3]
    parallel_safe: false
    depends_on: []
    done: true
  - id: t3
    title: cplat component build deps adds the one dependency task or escalates
    files: [scripts/cplat/builddeps.py, scripts/cplat/buildcmd.py, scripts/cplat/cplat.py]
    covers: [AC-234.4, AC-234.5]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: Headless records take the last escalated child's escalation, reasons without noise
    files: [scripts/cplat/escalation_noise.py, scripts/cplat/runs.py, scripts/cplat/headless.py, scripts/cplat/dispatch_units.py]
    covers: [AC-234.6, AC-234.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Runs report fills old headless escalations, cleans top reasons, prints the classified spend share
    files: [scripts/cplat/runs_report.py]
    covers: [AC-234.6, AC-234.7, AC-234.8]
    parallel_safe: true
    depends_on: [t4]
    done: true
  - id: t6
    title: Build, tester and product-manager prompts, spec format reference, docs, versions and changelog
    files: [plugins/component/commands/build.md, plugins/svc/agents/tester.md, plugins/svc/agents/product-manager.md, plugins/svc/skills/spec-format/references/spec.md, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/svc/agents/tester.yml, docs/rules/plugins/svc/agents/product-manager.yml, docs/rules/plugins/svc/skills/spec-format/references/spec.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, docs/changelog.d/1261-guard-tests-and-missing-dependencies.changed.md]
    covers: [AC-234.1, AC-234.2, AC-234.4, AC-234.5]
    parallel_safe: false
    depends_on: [t1, t3]
    done: true
---

# Plan — 234 Unattended runs settle guard tests and missing dependencies and record why they stop

Levels: t1, t2 (sequential, they share `quiet_red.py` and `red_scope.py`), t4 (parallel) → t3, t5 (parallel) → t6. The contract is `design.md`, section Contract; each task copies the parts it touches.

## t1 — Guard marker and the guard judgement of the red check

**Files:** scripts/cplat/spec.py, scripts/cplat/red_guard.py, scripts/cplat/red_scope.py, scripts/cplat/quiet_red.py
**Covers:** AC-234.1, AC-234.2
**Goal:** a criterion ending with `(guard)` (alone or with `(smoke)` in either order) is a guard; the red check prints `passes (guard: <AC>)` for a passing test that traces only to guards and counts it toward exit 0, prints `<class> (guard: <AC> must pass)` for one that does not pass, and prints the `on escalation:` line whose tail names the `(guard)` fix for passing tests of unmarked criteria. First build and amended spec alike.

**Implementation notes:**
- `spec.py`: `GUARD_MARK` and the widened `SMOKE_MARK` of the contract; `AC.guard: bool = False`; `Spec.guard_acs()`. `smoke_acs()` keeps working for `(smoke) (guard)`.
- `red_guard.py` (new): `specs(root, spec_ref) -> list[Spec]` (the `--spec` spec, else `spec.judged_specs(root)`); `criteria(path, test, specs) -> set[str]` via `red_scope.test_criteria` per spec; `relabel(rows, specs, root, files) -> rows` (only rows whose criteria are non-empty and all guards; `skipped` rows unchanged; a row whose class contains `(missing dependency:` unchanged, matched by that text so this task does not wait for t2); `counts(cls) -> bool` (`missing behaviour` or `passes (guard:`); `escalation_line(rows, specs, root, files) -> str | None`.
- `quiet_red.run`: without a scope, relabel then `rc = 0` iff judged rows exist and all count; print `on escalation:` after the summary when rc is 1 and no row is `regression`. Summary adds `<n> passes (guard)` and counts `test error` by prefix.
- `red_scope.apply`: for a row whose criteria meet `sc.changed`, apply the same relabel when all its criteria are guards; such a row counts as `ok` when it is `passes (guard: …)`.
- Keep `buildtests.py` unchanged: its first-build line has no `--spec` (AC-205.8).

**Done when:** the acceptance tests of AC-234.1 and AC-234.2 pass, and the AC-205.5 / AC-205.8 tests still pass (`cplat quiet test-fast -- tests/cplat/test_205_red_check.py tests/cplat/test_205_amended_red_check.py tests/cplat/test_red_check_partial_spec.py` plus the 234 tests).

## t2 — Red check names a missing package, fixture or executable

**Files:** scripts/cplat/test_progress/cplat_red_check.py, scripts/cplat/quiet_red.py, scripts/cplat/red_scope.py
**Covers:** AC-234.3
**Goal:** a pytest red test that errors on a missing dependency prints `test error (missing dependency: <kind> <name>) — <exception line>`, also when non-test code raised it; the record file lists the missing dependencies for t3.

**Implementation notes:**
- Plugin `_describe`: add `fixture` (the `argname` of a `FixtureLookupError`), `fixture_defined` (the name is in the session's fixture manager definitions; `None` when that cannot be read), `errno` and `filename` of an `OSError`. Recording never changes the run, as today.
- `quiet_red`: `_missing_dependency(rec, code) -> tuple[kind, name] | None` with the three rules of the contract (package: today's `not top_file` branch of `_import_class`; fixture: plus a static scan of the repo's test globs and every `conftest.py` for a fixture-decorated `def <name>(`; executable: `FileNotFoundError` with errno 2 and a frame in stdlib `subprocess.py`, `os.py` or `asyncio/base_subprocess.py`).
- Call it in `_judge_collect` and in `_judge_test` after rule 3 and before rule 4. Class `f"{ERROR} (missing dependency: {kind} {name})"`; exception line as today (`<top> is not installed: add it to the dev dependencies` for a package).
- `missing_dependency(cls) -> tuple[str, str] | None` parses a class back (public; t3 uses it).
- `_write_record`: add `"missing": [{"node", "kind", "name"}]` from the rows.
- `red_scope.apply`: a missing-dependency row outside the changed criteria keeps its class (never `regression`) and makes the exit 1.

**Done when:** the acceptance tests of AC-234.3 pass and the AC-205 red-check tests pass as the Phase 1 tester left them (their `is not installed` cases now expect the missing-dependency class, design.md, Decisions).

## t3 — cplat component build deps adds the one dependency task or escalates

**Files:** scripts/cplat/builddeps.py, scripts/cplat/buildcmd.py, scripts/cplat/cplat.py
**Covers:** AC-234.4, AC-234.5
**Goal:** `cplat component build deps <spec> [--json] [--repo DIR]` behaves exactly as the table in design.md (exit 0 / 2 / 3 / 4, text and JSON), so that the build adds at most one dependency-files-only task per build and escalates with cause `environment` when it did not settle the missing names.

**Implementation notes:**
- Read `<git dir>/cplat-red-check.json` (`quiet_red.RECORD_FILE`) and its `missing`.
- The dependency task: id `deps` (`deps-red` if taken), `added_by: red-check`, `covers: []`, `depends_on: []`, `parallel_safe: false`, files = the root files of the repo for which `spec.dependency_file` holds and that exist; written with `spec.save`, a prose section `## deps — Add the missing dependencies` listing each `<kind> <name>` and its tests; committed with `core.git_identity` and `--signoff` as `chore(plan): <spec_id> add dependency task deps`.
- An existing `added_by: red-check` task means the one task has run: escalate when `missing` is non-empty or `git diff --name-only <task commit>..HEAD` names no dependency file; else `settled`.
- The new task must satisfy `spec.before_tests` and keep `cplat spec check` green for a `building` spec.
- `buildcmd.main`: route `deps` like `tests`; `cplat.py` usage line lists `deps`.

**Done when:** the acceptance tests of AC-234.4 and AC-234.5 pass.

## t4 — Headless records take the last escalated child's escalation, reasons without noise

**Files:** scripts/cplat/escalation_noise.py, scripts/cplat/runs.py, scripts/cplat/headless.py, scripts/cplat/dispatch_units.py
**Covers:** AC-234.6, AC-234.7
**Goal:** an escalated `cplat headless` record holds the reason and cause of the last escalated child it drove; every recorded escalation reason is free of a trailing status word or JSON fragment, with the child's reason or `no message` for a reason that is noise in full.

**Implementation notes:**
- `escalation_noise.py` (new, pure): `NOISE_WORDS`, `noise(text)`, `clean(reason, fallback=None)`, `last_escalated(children)` as in the contract.
- `runs.finish`: clean the reason with the fallback of the record's own `escalated_children`; for a record with `parent`, append the cleaned entry to the parent's active record under the same lock (no-op when the parent is not active). Redaction unchanged.
- `headless._main` finally block: for outcome `escalated`, read `runlog.active(rid)` before `runlog.finish`; child first, then today's escalations, then `{"reason": state["result"], "cause": "unknown"}`; pass the child's `run_id` as `run`. The dispatch result's `cause` follows the same escalation.
- `dispatch_units._classify`: build the draft and fix reasons, then `clean` them, so `…: finished` becomes `the fix run ended without a pull request`.

**Done when:** the acceptance tests of AC-234.6 (record side) and AC-234.7 (record side) pass, and the existing headless, runs and dispatcher tests pass.

## t5 — Runs report fills old headless escalations, cleans top reasons, prints the classified spend share

**Files:** scripts/cplat/runs_report.py
**Covers:** AC-234.6, AC-234.7, AC-234.8
**Goal:** `cplat platform runs report` (text and `--json`) reads an escalated `headless` record with an empty escalation from its children, counts top reasons after `clean`, and prints `classified escalated headless spend: <x> %` (`classified_spend_share` in JSON, `null` without such cost); stored records stay unchanged.

**Implementation notes:**
- `fill_headless(kept, records) -> list[dict]`: copies, never mutation of the parsed records; children by `ships` or `parent`; last by `ended_at`; cause from `escalation_rules.effective`.
- Use the filled records for `causes`, `escalations` (top reasons, cleaned with the child fallback) and `unclassified`.
- `aggregate_classified_spend(filled) -> float | None` (known cost as in `aggregate_unattended`); text line after the `Unclassified escalations` block.
- The post-release measure of AC-234.8 is read from this report; nothing else to build.

**Done when:** the acceptance tests of AC-234.6 (report side), AC-234.7 (report side) and AC-234.8 pass, and the existing runs-report tests pass.

## t6 — Build, tester and product-manager prompts, spec format reference, docs, versions and changelog

**Files:** plugins/component/commands/build.md, plugins/svc/agents/tester.md, plugins/svc/agents/product-manager.md, plugins/svc/skills/spec-format/references/spec.md, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/svc/agents/tester.yml, docs/rules/plugins/svc/agents/product-manager.yml, docs/rules/plugins/svc/skills/spec-format/references/spec.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, docs/changelog.d/1261-guard-tests-and-missing-dependencies.changed.md
**Covers:** AC-234.1, AC-234.2, AC-234.4, AC-234.5
**Goal:** the build runs the dependency task and escalates with the red check's `on escalation:` text; the tester leaves guard passes; product managers mark guards; the change ships as svc 4.17.0 and component 1.31.0 with a changelog fragment.

**Implementation notes:**
- `build.md` Phase 1, red-check bullet: `(missing dependency: …)` lines never go to the tester and use no round: run `cplat component build deps <id>`; exit 3 → a coder on the task without isolation, `cplat spec task-done <id> <task>`, commit, red check again, `deps` again; exit 4 → escalate with its `ESCALATE` text and `--cause environment` before any other coder. `passes (guard: …)` lines stay like `passes (not judged …)`. After 2 rounds escalate with the `on escalation:` text. Each new sentence carries its reason.
- `tester.md` (svc) step 3: guard lines and missing-dependency lines are not the tester's.
- `product-manager.md` rule 2 and the format reference's criteria list: `(guard)` next to `(smoke)`, with its reason (note 2).
- Register entries (spec 168) for every new or reworded rule sentence in the four prompts (next free `R<n>`, class `practice`, `source: spec 234`); interface-marked test pins stay verbatim.
- Prompt size: keep the four prompts at or below their bytes before the change by tightening their own wording; only if that cannot hold, run the two benchmarks and `cplat platform rules rebaseline --reason "<why>"` (which writes `docs/rules/register.yml`).
- `docs/unattended-delivery.md`: the `(guard)` marker beside the smoke marker; the dependency task in the build's red phase.
- Versions: svc 4.16.3 → 4.17.0 and component 1.30.1 → 1.31.0 in `marketplace.json` and both `plugin.json`. Fragment per `docs/changelog.d/README.md` (`(#1261).`, "Update the plugins").

**Done when:** `cplat platform rules check` passes, `cplat platform pr-check` reports no version, fragment or rules-baseline error, the prompt-structure tests (`tests/cplat/test_205_build_red_check.py`, `tests/cplat/test_205_amended_red_check.py`, `tests/cplat/test_runs_agents.py`, `tests/cplat/test_lean_prompts.py`) pass, and the acceptance tests of the covered criteria that read the prompts pass.
