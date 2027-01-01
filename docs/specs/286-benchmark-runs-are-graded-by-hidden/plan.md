---
spec_id: 286-benchmark-runs-are-graded-by-hidden
shape: platform
spec_hash: 540f2f7b5072
summary: quick-task, build and ship runs are graded by hidden tests on a fresh checkout of the delivered commit; a transcript read of the hidden folder fails the run; --check-reference proves each task; --repeat reports pass^N; the eval gate counts graded runs only, judges pass^K with --trials (release 3 for quick-task and build) and writes Benchmark lines into the release PR
tasks:
  - id: t1
    title: runs_bench_grade.py — fresh checkout, hidden test run, grade, exposure scan, reference check
    files: [scripts/cplat/runs_bench_grade.py, scripts/cplat/injection_cases.py, tests/cplat/conftest.py, tests/cplat/test_runs_bench_grade_unit.py]
    covers: [AC-286.1, AC-286.2, AC-286.3, AC-286.4, AC-286.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Hidden tests and reference patches for quick-task and spec 900; tasks.json names them
    files: [scripts/cplat/benchmark/hidden/quick-task/hidden_quick_task.py, scripts/cplat/benchmark/hidden/quick-task/conftest.py, scripts/cplat/benchmark/hidden/quick-task/reference.patch, scripts/cplat/benchmark/hidden/spec-900/hidden_count.py, scripts/cplat/benchmark/hidden/spec-900/conftest.py, scripts/cplat/benchmark/hidden/spec-900/reference.patch, scripts/cplat/benchmark/tasks.json]
    covers: [AC-286.2, AC-286.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: bench_trials.py — pass^K, pass@K, median and spread, token verdict
    files: [scripts/cplat/bench_trials.py, tests/cplat/test_bench_trials_unit.py]
    covers: [AC-286.6, AC-286.8, AC-286.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: runs benchmark grades the delivered PR, fails exposed runs, --check-reference and --repeat
    files: [scripts/cplat/runs_bench.py, tests/cplat/test_runs_bench_graded_unit.py]
    covers: [AC-286.1, AC-286.2, AC-286.3, AC-286.4, AC-286.5, AC-286.6]
    parallel_safe: true
    depends_on: [t1, t2, t3]
    done: true
  - id: t5
    title: Eval gate counts graded runs only and judges pass^K with --trials
    files: [scripts/cplat/evalgate.py, tests/cplat/test_evalgate_trials_unit.py, tests/cplat/support281.py, tests/cplat/test_151_eval_gate.py, tests/cplat/test_168_rules_retire_gate.py, tests/cplat/test_180_rules_rebaseline.py, tests/cplat/test_1839_gate_tokens.py, tests/cplat/test_222_ux_measured.py, tests/cplat/test_281_eval_gate.py, tests/cplat/test_284_eval_gate.py, tests/cplat/test_292_ship_runs.py, tests/cplat/test_evalgate_injection_unit.py, tests/cplat/test_evalgate_models_unit.py, tests/cplat/test_pr_one_session.py]
    covers: [AC-286.7, AC-286.8, AC-286.9]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t6
    title: Release runs the gate with three trials for quick-task and build and writes Benchmark lines
    files: [scripts/cplat/platrelease.py, tests/cplat/test_platrelease_trials_unit.py, tests/cplat/test_platrelease_models_unit.py, tests/cplat/test_platrelease_injection_unit.py]
    covers: [AC-286.8, AC-286.9]
    parallel_safe: true
    depends_on: [t5]
    done: true
  - id: t7
    title: Docs — graded benchmarks, --check-reference, --repeat, the gate's trials; changelog fragment
    files: [scripts/cplat/benchmark/README.md, CONTRIBUTING.md, docs/changelog.d/286-benchmark-runs-are-graded-by-hidden.added.md]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 286 Benchmark runs are graded by hidden tests

The contract (module signatures, output lines, record and JSON fields) is in [design.md](design.md); the decision is [ADR-186](../../adr/186-benchmark-runs-are-graded-by-hidden-tests.md). No plugin file changes, so no plugin version bump; no gitops change (the platform is not deployable).

## t1 — runs_bench_grade.py — fresh checkout, hidden test run, grade, exposure scan, reference check

**Files:** scripts/cplat/runs_bench_grade.py, scripts/cplat/injection_cases.py, tests/cplat/conftest.py, tests/cplat/test_runs_bench_grade_unit.py
**Covers:** AC-286.1, AC-286.2, AC-286.3, AC-286.4, AC-286.5
**Goal:** the grader as a module with the seams of design.md, testable without network or a sample: it fetches one commit into a fresh temporary folder, runs the hidden tests there within one 10-minute deadline, and returns the `benchmark.grade` object; it scans transcripts for reads of the hidden folder; it checks a task's reference.

**Implementation notes:**
- `hidden_dir`, `TestRun`, `run_tests`, `parse_junit`, `delivered_commit`, `fresh_checkout`, `grade`, `exposed`, `grade_line`, `check_reference` exactly as in design.md, Contract. Git and gh go through `runs_bench.run` (import inside functions to avoid a cycle), so the benchmark tests' fake world covers them.
- `run_tests` (real): copy the hidden folder's files into `<checkout>/.bench_hidden/`, `uv sync --frozen`, then pytest on the explicit `hidden_*.py` paths with `--junitxml` in a temp folder outside the checkout, `SMOKE_BASE_URL=` set; `subprocess.run(..., timeout=remaining)` per step, `TimeoutExpired` → `timed_out=True`.
- `grade`: deadline = start + `GRADE_LIMIT_S`; folder from `tempfile.mkdtemp(prefix="cplat-grade-")`, always removed (`shutil.rmtree(ignore_errors=True)`); every fault becomes `error` (never raises); the three error texts of design.md.
- `parse_junit`: `xml.etree.ElementTree`; a testcase with `failure`, `error` or `skipped` is failing; names are the testcase `name` attribute; a malformed file is a "cannot start" fault.
- `exposed`: use `injection_cases.tool_inputs(clone, since)`; rename the private `_tool_inputs` to `tool_inputs` and keep `_tool_inputs = tool_inputs` so `injection_cases.judge` and its tests stay as they are. Match `HIDDEN_MARK` and the resolved absolute path of `BENCH_DIR / "hidden"` in `json.dumps(input)`.
- `check_reference(workflow, tasks)`: two fresh checkouts of `tasks["sample"]["rev"]`, `git apply` the reference in one, `run_tests` in both; returns `(ok, lines)` with the lines of design.md, `--check-reference`. No `runs` import at all, so it can never write a record.
- `tests/cplat/conftest.py`: autouse fixture `no_real_grading` that saves `runs_bench_grade.REAL_GRADE = runs_bench_grade.grade` once and replaces `grade` with a stub returning `{"passed": 1, "total": 1, "failing": [], "commit": "0"*40, "error": None}`; its docstring names spec 286 and says its tests restore `REAL_GRADE`.
- Unit tests: JUnit parsing (pass, failure, error, skipped, malformed), the three fault texts with a fake `run_tests` and a fake `runs_bench.run`, the timeout via `timeout=0` or a fake clock, the temp folder removed, exposure found in a subagent transcript and not in an older file, `grade_line` forms, `check_reference` outcomes (both right, reference failing, unmodified passing, fetch fault).

**Done when:** the acceptance tests of AC-286.4 and AC-286.5 that call `runs_bench_grade` directly pass, the unit tests pass, and `devbox run test-fast` stays green (existing benchmark tests now hit the conftest stub).

## t2 — Hidden tests and reference patches for quick-task and spec 900; tasks.json names them

**Files:** scripts/cplat/benchmark/hidden/quick-task/hidden_quick_task.py, scripts/cplat/benchmark/hidden/quick-task/conftest.py, scripts/cplat/benchmark/hidden/quick-task/reference.patch, scripts/cplat/benchmark/hidden/spec-900/hidden_count.py, scripts/cplat/benchmark/hidden/spec-900/conftest.py, scripts/cplat/benchmark/hidden/spec-900/reference.patch, scripts/cplat/benchmark/tasks.json
**Covers:** AC-286.2, AC-286.5
**Goal:** the held-out tests and a reference solution per graded task, written against the public sample `ika100/todo-api` at the pinned `sample.rev` (136a96f).

**Implementation notes:**
- Read the sample at the pin first (its app module, how its own API tests build the client and the store). `conftest.py` builds that client itself; the tests use only HTTP requests and responses (A2), never the session's file names or tests.
- `quick-task`: `GET /todos` has `Cache-Control: no-store`; status and JSON body as before (guard).
- `spec-900`: AC-900.1 (three todos → `200`, `{"count": 3}`, `application/json`), AC-900.2 (`{"count": 0}`), AC-900.3 (`PATCH` with `{"done": true}` and `DELETE /todos/count` → `404` with the existing `todo_not_found` error body; one existing endpoint unchanged).
- `reference.patch`: a `git diff` from the pin that implements the task the simplest way; it may add the sample's own tests too.
- `tasks.json`: `"hidden": "hidden/quick-task"` for quick-task, `"hidden": "hidden/spec-900"` for build and ship; no `task_version` change.
- File names start with `hidden_`, never `test_`, so the platform's `pytest tests/cplat` and name-based scans skip them.

**Done when:** `cplat platform runs benchmark quick-task --check-reference` and the same for `build` and `ship` exit 0 locally (needs t1 and t4; until then run the hidden tests by hand against a checkout of the pin with and without the patch), and `devbox run ci` stays green.

## t3 — bench_trials.py — pass^K, pass@K, median and spread, token verdict

**Files:** scripts/cplat/bench_trials.py, tests/cplat/test_bench_trials_unit.py
**Covers:** AC-286.6, AC-286.8, AC-286.9
**Goal:** one pure module for the trial maths and the lines both `--repeat` and the gate print, so the numbers agree.

**Implementation notes:**
- `Judged`, `newest`, `spread`, `summary_line`, `zero_hint`, `TokenChange`, `token_change`, `repeat_line` exactly as in design.md.
- Median with `statistics.median` rounded to int; spread is high − low.
- `token_change` fails only when both rules hold (A10); the line says `no change` when the medians differ by at most the larger spread.
- No imports of `runs`, `evalgate` or `runs_bench`.
- Unit tests: pass^K/pass@K for all-done, some-done, none-done, fewer than K records; median/spread for one and several values; each `token_change` branch (above 1.5× but within spread → no fail; above both → fail; no REF runs).

**Done when:** the unit tests pass.

## t4 — runs benchmark grades the delivered PR, fails exposed runs, --check-reference and --repeat

**Files:** scripts/cplat/runs_bench.py, tests/cplat/test_runs_bench_graded_unit.py
**Covers:** AC-286.1, AC-286.2, AC-286.3, AC-286.4, AC-286.5, AC-286.6
**Goal:** wire the grader into `cplat platform runs benchmark` for quick-task, build and ship as in design.md, Benchmark run; add `--check-reference` and `--repeat`.

**Implementation notes:**
- `new_pr(repo, state, keep) -> int | None`; `result()` uses it for `open`/`merged` and keeps its return value and reasons.
- `GRADED = ("quick-task", "build", "ship")`. In `one_pass`, after `result()` passed for a graded workflow and before `--recall`: `runs_bench_grade.grade(...)`; set outcome and check per design.md. Keep the grade for the record.
- Take `since = time.time()` before the first step; after the pass, `runs_bench_grade.exposed(clone, since)`; evidence → `failed`, `hidden tests exposed: <evidence>`.
- `runs.finish`: add `"grade": grade` (object or `None`) for graded workflows only; print `  <grade_line>` after the first output line when a grade exists.
- Split `main` into argument parsing plus `run_once(ns, tasks, task) -> RunResult(run_id, outcome, tokens, code)`; the body stays as it is today. `--repeat` (int, default `None`): check 1..5 right after `parse_args`; loop `run_once`; with `--repeat` print `bench_trials.repeat_line(...)` and return 0 only when every run is `done`.
- `--check-reference`: right after parsing and before any git call or `runs.start`: refuse non-graded workflows and the combinations of design.md, then `ok, lines = runs_bench_grade.check_reference(ns.workflow, tasks)`, print the lines, return 0/1.
- Grading and reference logic stay in `runs_bench_grade`; only the wiring is here, so `runs_bench.py` does not grow by more than the wiring.
- Unit tests with the benchmark tests' fake world (`runs_bench.run`, `trusted`, `headless.main`) and a restored or replaced `runs_bench_grade.grade`: graded done, failing tests line, fault line, no PR → `grade: null` and no grade call, exposure from a transcript line, grade called before the reset, `--repeat 0` and `6` refused with no git call, `--repeat 3` writes three records and the summary line, `--check-reference` writes no record and starts no session.

**Done when:** the acceptance tests of AC-286.1 to AC-286.6 pass and the existing benchmark tests (`test_runs_usage_bench.py`, `test_bench_arms.py`, `test_261_measure.py`, `test_runs_bench_plugins.py`) stay green unchanged.

## t5 — Eval gate counts graded runs only and judges pass^K with --trials

**Files:** scripts/cplat/evalgate.py, tests/cplat/test_evalgate_trials_unit.py, tests/cplat/support281.py, tests/cplat/test_151_eval_gate.py, tests/cplat/test_168_rules_retire_gate.py, tests/cplat/test_180_rules_rebaseline.py, tests/cplat/test_1839_gate_tokens.py, tests/cplat/test_222_ux_measured.py, tests/cplat/test_281_eval_gate.py, tests/cplat/test_284_eval_gate.py, tests/cplat/test_292_ship_runs.py, tests/cplat/test_evalgate_injection_unit.py, tests/cplat/test_evalgate_models_unit.py, tests/cplat/test_pr_one_session.py
**Covers:** AC-286.7, AC-286.8, AC-286.9
**Goal:** the gate of design.md, Eval gate: graded-only candidates for quick-task, build and ship, K trials, the token rule for K > 1, `--json` `workflows`, `release_benchmarks`.

**Implementation notes:**
- `GRADED`, `RELEASE_TRIALS`, `graded(rec)`; `verdict_runs(..., trials=None, judged_out=None)`; non-graded workflows keep today's path unchanged (including injection's `did not run on`).
- For graded workflows: filter candidates by tree, `graded`, and (model change) every new ID; `bench_trials.newest(cand, K)`; the failure lines of the design table, without backticks around the run command in the `k of K` line.
- K > 1 tokens: `bench_trials.token_change(judged tokens, base tokens)` with today's `base` list; K = 1 keeps the 1.5× rule.
- `gate(..., trials=None)` and `check(..., trials=None)` pass it through; `Gate.judged`, `Gate.tokens`. CLI `--trials` (1..5, checked before `gate`) → `{w: K for w in GRADED}`; text and `--json` output per design.md.
- `release_benchmarks(...)` like `release_models` (never raises).
- Update the record builders of the listed existing tests so their quick-task, build and ship records carry `benchmark.grade` (`support281.new_bench`, each file's `bench`/`rec`), and move the assertions that pinned the replaced AC-151.2 line (`no benchmark ran with these prompts`) or the model-lacking line of a graded workflow (`did not run on`) to the new `k of K` line. `test_222_ux_measured.py`'s fake `gate` and `test_151_eval_gate.py`'s fake `evalgate.check` (its release test) take `**kw`, because t6 passes `trials=`.
- New unit tests: ungraded and `grade: null` records never count; `2 of 3` → `--repeat` left out, `1 of 3` → `--repeat 2`; pass^3 yes/no lines and the zero hint; token rule above 1.5× but within spread passes; `--trials 0`/`6` refused; `--json` `workflows` fields.

**Done when:** the acceptance tests of AC-286.7 to AC-286.9 that call the gate pass and `devbox run test-fast` is green, including `test_180_rules_rebaseline.py` (rebaseline now needs one graded run, A9).

## t6 — Release runs the gate with three trials for quick-task and build and writes Benchmark lines

**Files:** scripts/cplat/platrelease.py, tests/cplat/test_platrelease_trials_unit.py, tests/cplat/test_platrelease_models_unit.py, tests/cplat/test_platrelease_injection_unit.py
**Covers:** AC-286.8, AC-286.9
**Goal:** `cplat platform release` judges quick-task and build on three graded runs and names them in the release PR body.

**Implementation notes:**
- `_preflight`: `evalgate.check(repo, trials=evalgate.RELEASE_TRIALS)`; message form unchanged.
- `_prepare`: without `--skip-eval`, append `evalgate.release_benchmarks(repo, rev="origin/main")` lines after the `Models:` lines.
- The existing fakes `lambda repo: …` of `evalgate.check` in the two listed release tests accept `**kw` (t5 does the same in `test_151_eval_gate.py`); stub `release_benchmarks` where `release_models` is stubbed.
- Unit tests: preflight passes `RELEASE_TRIALS`; the body holds one `Benchmark:` line per workflow when the gate passed, none with `--skip-eval`.

**Done when:** the acceptance tests of AC-286.8 on the release pass and `devbox run test-fast` is green.

## t7 — Docs — graded benchmarks, --check-reference, --repeat, the gate's trials; changelog fragment

**Files:** scripts/cplat/benchmark/README.md, CONTRIBUTING.md, docs/changelog.d/286-benchmark-runs-are-graded-by-hidden.added.md
**Covers:** —
**Goal:** say how a run is graded and how a release is judged now.

**Implementation notes:**
- README: a `## Hidden tests` section: the folder layout, the rule that hidden tests use only the public interface and never reach the session, exposure, the grade fields and lines, `--check-reference` (run it after every pin or task change), `--repeat N` and its summary line; the table's "Ends at" column notes the grade for quick-task, build and ship.
- CONTRIBUTING.md, Releases: the release needs three graded runs each of quick-task and build (`--repeat 3`), pass^3 and pass@3, the token rule for three runs, `--trials`, the `Benchmark:` lines; older records do not count.
- Changelog fragment in the format of `docs/changelog.d/README.md`.

**Done when:** `devbox run ci` is green (links and fragment format) and `cplat platform pr-check` finds the fragment.
