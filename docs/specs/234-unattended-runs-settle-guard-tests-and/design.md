# Design — 234 Unattended runs settle guard tests and missing dependencies and record why they stop

## Decisions

- **`(guard)` is a trailing criterion marker read by `spec.py`, like `(smoke)`** (A1). `SMOKE_MARK` and a new `GUARD_MARK` both accept the other marker after them, so `(smoke) (guard)` and `(guard) (smoke)` both carry both. ADR: `guard-criteria-pass-at-red-time` (to be created with `cplat adr add`, see "ADR texts" below).
- **The guard judgement is a relabel step after `quiet_red.classify`**, in a new module `red_guard.py`, not a fifth class in the classifier: `classify` keeps judging exceptions only, and the step that knows the spec (guards, criteria per test) relabels rows, as `red_scope.apply` already does for amended specs (AC-234.1). The amended path calls the same relabel for the tests of changed criteria.
- **A first build finds its spec without `--spec`.** `cplat component build tests <id> --red` keeps its line for a first build (AC-205.8 pins it). Without `--spec`, `quiet test-fast --red` takes the guard criteria from `spec.judged_specs(root)` (the `building` specs and the spec of the clone's open ship run), which is the spec Phase 1 is building. With `--spec` it uses that spec.
- **The AC-234.2 reason is printed by the red check, not composed by the orchestrator**: a line `on escalation: <reason>` follows the summary whenever the exit is 1 and no `regression` line is printed. After 2 tester rounds the build escalates with that text verbatim, so the `(guard)` hint cannot be lost in a prompt. It is printed for amended specs too, since a passing test of a changed unmarked criterion has the same fix.
- **A missing dependency stays class `test error`** with the suffix `(missing dependency: <kind> <name>)` (A5). It is detected before the frame rules (rule 8 of the classifier), so an executable that non-test code fails to start is no longer `missing behaviour` (note 1). In an amended spec's run, such a row is never relabelled `regression`: the environment is at fault, not the built code.
- **The dependency task is added by a command, `cplat component build deps <spec>`**, from the missing-dependency list the red check writes into its record file (`<git dir>/cplat-red-check.json`). The orchestrator passes no names, so none are lost or mistyped, and "at most once per build" is the presence of the task in `plan.md` (AC-234.4, AC-234.5). ADR: `red-missing-dependency-gets-one-dependency-task`.
- **The dependency task runs before the tester sees the other lines**: coder, then the red check again on the unchanged tests, then `deps` again; the remaining `test error` / `passes` lines of that second check go to the tester as round 1. Running tester and coder at once would put two writers on the feature branch, and the second check prints the same lines for unchanged tests (AC-234.4).
- **A child run hands its escalation to its parent's active record when it finishes** (`escalated_children` in the parent's active record), so `cplat headless` finds the last escalated child without reading the store (AC-234.6). Records already stored are filled at report time from the children named by `ships` (or whose `parent` is the record's `run_id`), in memory only.
- **The headless record without an escalated child keeps the escalation it sets today** (preflight, budget, environment pause, no progress, loop guard: AC-087, AC-088.18, AC-126.7, AC-202.3); only where it sets none does it record cause `unknown` with its stop reason. Departs from the letter of AC-234.6 ("without an escalated child, the cause is `unknown`") for those five stops, because they already carry a known cause and the spec's non-goals exclude changing how causes are chosen; the share AC-234.8 measures only rises.
- **Noise is cleaned by one pure function, `escalation_noise.clean`**, used by `runs.finish` (record time), `runs_report` (count time) and the dispatcher's draft and fix units (note 3), so the three cannot disagree (AC-234.7). It strips repeatedly, so `x: done: finished` becomes `x`.
- **The success measure of AC-234.8 (first 14 days after the release) is read from the report**, not built: the plan builds the `classified escalated headless spend` figure; the done share and the spend share are the existing spec 131 lines.
- **Existing AC-205.5 tests that assert `test error` for a missing package** (`tests/cplat/test_205_red_check.py`, the `is not installed` cases) are narrowed by AC-234.3. The tester updates their expected class in Phase 1, before the tests freeze, since coders never edit acceptance tests; the `… is not installed: add it to the dev dependencies` exception text stays.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/spec.py` | `GUARD_MARK`; `AC.guard`; `Spec.guard_acs()`; `SMOKE_MARK` accepts a following `(guard)` | changed |
| `scripts/cplat/red_guard.py` | guard criteria of the judged spec(s); relabel rows; the `on escalation:` reason | new |
| `scripts/cplat/red_scope.py` | `apply`: guard relabel for changed criteria; missing-dependency rows never `regression` | changed |
| `scripts/cplat/quiet_red.py` | missing-dependency detection; wiring of `red_guard`; summary counts by prefix; record file lists missing dependencies | changed |
| `scripts/cplat/test_progress/cplat_red_check.py` | records the fixture name of a fixture lookup error and whether the session defines it; `errno` and `filename` of an `OSError` | changed |
| `scripts/cplat/builddeps.py` | `cplat component build deps`: adds the dependency task, or escalates | new |
| `scripts/cplat/buildcmd.py`, `scripts/cplat/cplat.py` | route and list the `deps` subcommand | changed |
| `scripts/cplat/escalation_noise.py` | `clean(reason, fallback)`; `last_escalated(children)` | new |
| `scripts/cplat/runs.py` | `finish`: cleans the reason; hands an escalation to the parent's active record | changed |
| `scripts/cplat/headless.py` | an `escalated` invocation takes the last escalated child's escalation | changed |
| `scripts/cplat/dispatch_units.py` | draft and fix units build their reason through `clean` | changed |
| `scripts/cplat/runs_report.py` | fills empty headless escalations from children; cleans top reasons; `classified_spend_share` | changed |
| `plugins/component/commands/build.md`, `plugins/svc/agents/tester.md`, `plugins/svc/agents/product-manager.md`, `plugins/svc/skills/spec-format/references/spec.md` | guard marker, dependency task, escalation line | changed |

## Contract

### Spec marker (AC-234.1)

A criterion line (the `- **AC-…**` bullet line, not a continuation line) whose text ends with `(guard)`, optionally followed or preceded by `(smoke)` and whitespace, is a guard criterion:

```
GUARD_MARK = r"\(guard\)(\s*\(smoke\))?\s*$"
SMOKE_MARK = r"\(smoke\)(\s*\(guard\))?\s*$"
Spec.guard_acs() -> list[str]      # active guard criteria, in order
```

### Red check output (`cplat quiet test-fast --red [--spec <spec>] -- <files>`)

One line per test, sorted by node id, as in AC-205.5: `<node id>: <class>[ — <exception line>]`. New and changed classes:

| Situation | Line | Counts toward exit 0 |
|---|---|---|
| test traces only to guard criteria and passes | `<node>: passes (guard: <AC>[, <AC>])` | yes |
| test traces only to guard criteria and does not pass (missing behaviour or test error) | `<node>: <class> (guard: <AC>[, <AC>] must pass) — <exception line>` | no |
| test errors on a missing dependency (any criteria, guard or not) | `<node>: test error (missing dependency: <kind> <name>) — <exception line>` | no |

- "Traces to" is `red_scope.test_criteria` (own lines and name, else class, else file) against the active criteria of the judged spec(s); a test that traces to no criterion is judged as before.
- A test that traces to at least one criterion without the marker is judged as before (must be `missing behaviour`).
- `<kind> <name>`:
  - `package <top>`: an `ImportError` / `ModuleNotFoundError` naming a module that is not the repo's own code and whose top-level package has no file (today's `<pkg> is not installed` case). The exception line stays `<top> is not installed: add it to the dev dependencies`.
  - `fixture <name>`: a fixture lookup error (pytest `FixtureLookupError`, also when reported at setup) for a name the session does not define (`_arg2fixturedefs`, which covers installed plugins and collected `conftest.py`/test modules) and that no file of the repo's test globs or any `conftest.py` defines as a function decorated `@pytest.fixture` / `@fixture`.
  - `executable <name>`: a `FileNotFoundError` (errno `ENOENT`) whose traceback has a frame in the standard library's `subprocess.py`, `os.py` or `asyncio/base_subprocess.py`; `<name>` is the basename of the exception's `filename`. Whatever frame raised it.
  - Detection runs after the skip rule and before every other rule, at collection too.
- Summary line (last of the rows block): as today, with `test error` counted by prefix, plus `<n> passes (guard)` when there are any.
- After the summary, when the exit is 1 and no row is `regression`:

  `on escalation: wrong failures after 2 tester rounds: <node> (<class>: <exception line or "passes">); …[; if <AC>[, <AC>] keeps existing behaviour, mark it (guard) in the spec]`

  listing every row that does not count toward exit 0 except `missing dependency` rows. The `; if … in the spec` tail is present when at least one listed row is `passes` and traces to criteria without the marker; it names those criteria, sorted, and is the last text of the line (AC-234.2).
- Exit codes are unchanged: 0 when every judged row counts toward exit 0 and there is at least one, 1 otherwise, 2 usage, 124 gave up.
- Record file `<git dir>/cplat-red-check.json` gains `"missing": [{"node": str, "kind": "package"|"fixture"|"executable", "name": str}]` (empty list when none); `head`, `exit`, `files`, `at` are unchanged.

### `cplat component build deps <spec> [--json] [--repo DIR]` (AC-234.4, AC-234.5)

Reads the record file of the last red check.

| State | Effect | Exit | Text output |
|---|---|---|---|
| no record file | none | 2 | `deps: no red check recorded; run the line cplat component build tests <spec> --red prints` |
| `missing` empty, no dependency task in the plan | none | 0 | `none: the red check reports no missing dependency` |
| `missing` non-empty, no dependency task | appends the task to `plan.md`, commits it | 3 | `DEPENDENCY TASK deps: <kind> <name>[, …]` then `files: <f>, …` then `next: a coder runs task deps (no isolation); cplat spec task-done <spec> deps; run the red check again; then cplat component build deps <spec>` |
| dependency task present, `missing` empty and a dependency file changed since the task's commit | none | 0 | `settled: the dependency task deps added <kind> <name>[, …]` |
| dependency task present and (`missing` non-empty, or no dependency file changed since the task's commit) | none | 4 | `ESCALATE: missing dependency after one dependency task: <kind> <name>[, …]; tests: <node>[, <node>]` then `CAUSE: environment` |

- The task appended to `plan.md` (front matter), prose section appended to the body:

  ```yaml
  - id: deps                      # deps-red when the plan already has an id deps
    title: "Add the missing dependencies: <kind> <name>[, …]"
    files: [<every dependency file of the repo root that exists: pyproject.toml, uv.lock, requirements*.txt, devbox.json, devbox.lock, …>]
    covers: []
    parallel_safe: false
    depends_on: []
    added_by: red-check           # marks the build's one dependency task
  ```

  `spec.before_tests(task)` holds for it (only dependency files, `covers: []`), so `cplat component build schedule` lists it on `before tests:` and the plan check runs it as such. Commit: `chore(plan): <spec_id> add dependency task deps` with `--signoff`.
- On exit 4 the names come from `missing` when non-empty, else from the task's title; the tests from `missing`, else `none recorded`.
- `--json`: `{"spec": str, "state": "none"|"added"|"settled"|"escalate"|"no-record", "task": str|null, "missing": [...], "reason": str|null, "cause": "environment"|null}`.

### Escalations of headless runs (AC-234.6, AC-234.7)

- `runs.finish(run_id, outcome, escalation=…)`, for a record with `parent` and an escalation: under the store lock, appends `{"run_id", "reason", "cause", "cause_source", "rule"?, "ended_at"}` (after cleaning) to `escalated_children` of the parent's active record, when that record is still active.
- `escalation_noise.last_escalated(children) -> dict | None`: the entry with the greatest `ended_at`.
- `cplat headless`, outcome `escalated`: escalation = `{"reason": <child reason>, "cause": <child cause>, "run": <child run_id>}` of `last_escalated(active(rid)["escalated_children"])`; else the escalation it sets today (Decisions); else `{"reason": clean(state["result"]), "cause": "unknown"}`. `runs.finish` keeps an allowed stated cause, so the child's cause is kept as chosen for it (AC-087.16).
- `escalation_noise.clean(reason: str, fallback: str | None = None) -> str`:

  ```
  NOISE_WORDS = {done, finished, complete, completed, ok, success, escalated, failed, error, stopped}
  noise(t): s = t.strip(); w = s.strip(" \t.,;:!?'\"`()").lower()
            return w in NOISE_WORDS or s.startswith(("{", "[", '"')) or s.endswith(("}", "]"))
  clean(r, fallback):
      loop: if noise(r) -> return clean(fallback) if fallback and not noise(fallback) else "no message"
            head, sep, tail = r.rpartition(": ")
            if sep and noise(tail): r = head.rstrip(); continue
            return r
  ```

  `runs.finish` cleans with the fallback of the record's own last escalated child; redaction (AC-087.10) runs after, as today.

### `cplat platform runs report` (AC-234.6 to AC-234.8)

- Before aggregating, each kept `headless` record with outcome `escalated` and no escalation (missing, not a dict, or an empty `reason`) gets, in memory, the escalation of its last escalated child among all parsed records (children: `run_id` in its `ships`, or `parent` equal to its `run_id`; an escalation with a non-empty reason; greatest `ended_at`), with cause `escalation_rules.effective(child escalation).cause`; without one, `{"reason": clean(stop_reason), "cause": "unknown"}`. Stored records are not written.
- Top escalation reasons count `clean(reason, fallback=<the record's last escalated child reason>)`.
- New figure, text line placed after the `Unclassified escalations` block:

  `classified escalated headless spend: <x> %` with `<x>` = 100 × share, one decimal (`96.4`); `classified escalated headless spend: none` when there is no such cost.

  JSON: top-level key `classified_spend_share`: share as a fraction rounded to 3 decimals (`0.964`), `null` when the escalated `headless` records of the window have no known cost. Known cost as in the spec 131 figures: `usage.totals.cost_usd` a number and `usage.totals.cost_complete` not `false`. Share = cost of those records whose effective cause (after the fill) is not `unknown` ÷ cost of all of them.

### Prompts

- `build.md` Phase 1: missing-dependency lines go to `cplat component build deps` (exit 3: coder on the task, red check again, `deps` again; exit 4: escalate with its reason, `--cause environment`) and never to the tester; `passes (guard: …)` lines stay; after 2 rounds escalate with the `on escalation:` text.
- `tester.md` (svc): leave `passes (guard: …)` lines, a guard test must pass; a `(missing dependency: …)` line is not the tester's.
- `product-manager.md` and the spec format reference: a criterion that keeps existing behaviour ends with `(guard)`, next to `(smoke)`, so that its tests are expected to pass before the feature exists (note 2; register entry, spec 168).

## ADR texts

For the orchestrator to create with `cplat adr add` and fill (MADR):

1. `cplat adr add guard-criteria-pass-at-red-time --decision "A criterion ending with (guard) keeps existing behaviour: its tests must pass at red time"`
   - Context: the red check (ADR-121, ADR-131) refuses tests that pass before the feature exists; a criterion that keeps behaviour has only such tests; journey 36 and a run on 2026-12-06 escalated on them.
   - Decision: the spec marks such criteria `(guard)`; the red check expects their tests to pass, sends a failing one back to the tester, judges a test that also traces to an unmarked criterion by that criterion; the build never adds the marker itself.
   - Consequences: product managers mark guards; an unmarked guard still escalates, with a reason naming the fix.
2. `cplat adr add red-missing-dependency-gets-one-dependency-task --decision "A red test that errors on a missing package, fixture or executable gets one dependency task, then escalates as environment"`
   - Context: #956, #1221, #1254 each added a narrower plan rule; the next variant escalated again.
   - Decision: the pytest red check names the missing dependency; the build adds one dependency-files-only task, reruns the unchanged tests, and escalates with cause `environment` if anything is still missing; no further plan rule per variant.
   - Consequences: pytest repos only (other runners keep AC-205 A3); a fixture only a test file could define escalates after the one task.
