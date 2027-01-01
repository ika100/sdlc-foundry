# Design — 286 Benchmark runs are graded by hidden tests

## Decisions

- Grading by held-out tests and pass^K at the release gate is a lasting change to the gate of ADR-085. ADR: [docs/adr/186-benchmark-runs-are-graded-by-hidden-tests.md](../../adr/186-benchmark-runs-are-graded-by-hidden-tests.md).
- The hidden tests and reference solutions live in the platform repo under `scripts/cplat/benchmark/hidden/<task>/`, never under `plugins/` and never copied into the session's clone (AC-286.1). The session can still reach the platform checkout (`CPLAT_PLATFORM`), so a read is detected in the transcript: any tool input of the run's sessions that contains `benchmark/hidden` (A6).
- `build` and `ship` share one task folder, `hidden/spec-900/`, because both deliver spec 900; `quick-task` has `hidden/quick-task/`. `tasks.json` names the folder per workflow (`"hidden": "hidden/spec-900"`). Task versions do not change: the prompts are the same, and A7 keeps old records as token baseline.
- Hidden tests are self-contained pytest modules named `hidden_*.py` with their own `conftest.py`: they talk to the sample in-process over HTTP (FastAPI's test client on the sample's app, built the way the sample's own API tests build it at the pinned revision) and never import the session's tests or the sample's `tests/conftest.py`, which a session may change (A2). The `hidden_` prefix keeps the platform's own `pytest tests/cplat` and any name-based scan from collecting them; the grader passes the files explicitly.
- Grading runs inside the benchmark's single pass, after `result()` found the new PR and **before** the reset closes it, in a fresh `git init` + `git fetch --depth 1 <url> <commit>` folder from `tempfile.mkdtemp(prefix="cplat-grade-")`, removed afterwards (AC-286.2, A4). One 10-minute deadline covers fetch, `uv sync --frozen` and the test run.
- Only the hidden tests decide (A3). `--recall` still runs the sample's suite after a `done` grade, as before.
- A run whose session read the hidden location is still graded when it left a PR (the grade is evidence), but its outcome is `failed` with `hidden tests exposed`.
- The pass^K / pass@K maths, median and spread live in one pure module, `bench_trials.py`, used by `--repeat` and by the gate, so both report the same numbers.
- Graded workflows are `quick-task`, `build` and `ship` (`evalgate.GRADED`). For them the gate counts only records whose `benchmark.grade` is an object; `null` (no PR) and absent (older records) never count (AC-286.7, A7). The other workflows keep their rule of one newest record of the tree.
- `--repeat N` is accepted for every workflow `runs_bench.main` runs; only 1 to 5 is allowed (A11). Each run is one full `run_once` (prepare at the pin, session, grade, reset), so the next run starts from the reset sample (AC-286.6). `system-ship` keeps its own `--repeat`.
- `cplat platform rules rebaseline` needs no code change: it calls `verdict_runs` with the default of one trial and so now needs one graded run (A9).
- Existing tests that run a graded benchmark through a fake `run` would reach the real grader. Following the suite's seam pattern, `tests/cplat/conftest.py` gets an autouse fixture that replaces `runs_bench_grade.grade` with a stub that passes (`REAL_GRADE` keeps the original); spec 286's tests restore it.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/runs_bench_grade.py` | hidden folder loading, fresh checkout, test run, JUnit parse, `grade`, `exposed`, `check_reference`, output lines | new |
| `scripts/cplat/bench_trials.py` | pure: newest K, pass^K / pass@K, median and spread, token verdict for K > 1, the printed lines | new |
| `scripts/cplat/benchmark/hidden/quick-task/` | `hidden_quick_task.py`, `conftest.py`, `reference.patch` | new |
| `scripts/cplat/benchmark/hidden/spec-900/` | `hidden_count.py`, `conftest.py`, `reference.patch` | new |
| `scripts/cplat/benchmark/tasks.json` | `hidden` key for quick-task, build, ship | changed |
| `scripts/cplat/runs_bench.py` | `new_pr`, grading and exposure in the pass, `benchmark.grade`, `--check-reference`, `--repeat` via `run_once` | changed |
| `scripts/cplat/injection_cases.py` | `tool_inputs` made public (the old private name stays an alias) for the exposure scan | changed |
| `scripts/cplat/evalgate.py` | graded-only candidates, `--trials`, K judging, token rule for K > 1, `--json` `workflows`, `release_benchmarks` | changed |
| `scripts/cplat/platrelease.py` | preflight with `RELEASE_TRIALS`, `Benchmark:` lines in the release PR body | changed |

## Contract

### Hidden task folder (`scripts/cplat/benchmark/hidden/<task>/`)

| File | Content |
|---|---|
| `hidden_*.py` | one or more pytest modules; test names say the behaviour (`test_count_is_three_for_three_todos`) |
| `conftest.py` | the in-process HTTP client fixture, self-contained |
| `reference.patch` | `git apply`-able diff against `tasks.json` `sample.rev` that implements the task |

`quick-task`: `GET /todos` answers `Cache-Control: no-store`, status and body unchanged. `spec-900`: AC-900.1 to AC-900.3 through HTTP (`{"count": 3}` with `Content-Type: application/json`, `{"count": 0}`, `PATCH`/`DELETE /todos/count` → `404` `todo_not_found`). At least one test of each folder fails on the unmodified pin (A5).

`runs_bench_grade.hidden_dir(task: dict) -> Path` raises `PlatformError("benchmark <workflow> has no hidden tests: <path>")` when the folder, a `hidden_*.py` or `reference.patch` is missing.

### `runs_bench_grade` (seams in bold are what tests replace)

```python
HIDDEN_MARK = "benchmark/hidden"
GRADE_LIMIT_S = 600

@dataclass
class TestRun:
    code: int                  # pytest's exit code; 124 on timeout
    junit: str | None          # the JUnit XML text, None when pytest wrote none
    out: str                   # last lines of stdout/stderr, for the error reason
    timed_out: bool

def run_tests(checkout: Path, hidden: Path, timeout: float) -> TestRun:     # **tests replace this**
    """Copy hidden/* into <checkout>/.bench_hidden/, `uv sync --frozen --all-extras`, then
    `uv run --frozen --all-extras python -m pytest .bench_hidden/hidden_*.py -q -p no:cacheprovider --junitxml <tmp>/grade.xml`
    with SMOKE_BASE_URL="" and UV_PROJECT_ENVIRONMENT=<checkout>/.venv in the env; one deadline of `timeout` seconds over both."""

def parse_junit(xml: str) -> tuple[int, int, list[str]]:   # (passed, total, failing test names = the testcase `name`); errors and failures fail, skips count as failed
def delivered_commit(repo: str, pr: int, state: str) -> str:   # `gh pr view <pr> --repo <repo> --json headRefOid,mergeCommit`; open → headRefOid, merged → mergeCommit.oid (A1)
def fresh_checkout(url: str, commit: str, dest: Path) -> None: # git init, git fetch --depth 1 <url> <commit>, git checkout -q FETCH_HEAD; through runs_bench.run; raises GradeError(reason)
def grade(workflow: str, task: dict, repo: str, pr: int, state: str) -> dict:   # **conftest stubs this; REAL_GRADE is the original**; never raises
def exposed(clone: Path, since: float) -> list[str]:        # evidence "<Tool> <first 120 chars of the input>" of each tool input of the clone's transcripts (mtime >= since) containing HIDDEN_MARK
def grade_line(grade: dict) -> str
def check_reference(workflow: str, tasks: dict) -> tuple[bool, list[str]]
```

`grade(...)` returns the record's `benchmark.grade`:

```json
{"passed": 2, "total": 3, "failing": ["test_count_is_zero_without_todos"], "commit": "<40 hex>", "error": null}
```

On a grader fault `passed` and `total` are `null`, `failing` is `[]`, `commit` is the commit when it was known else `null`, and `error` is one of (AC-286.4):

- `cannot check out <commit7>: <git's last line>` (also when `delivered_commit` fails: `cannot find the commit of PR #<n>: <reason>`)
- `the hidden tests cannot start: <reason>` (`uv sync` failed, pytest wrote no JUnit file, pytest exit code 2 to 5)
- `grading took longer than 10 minutes`

`grade_line(grade)`:

- all passed: `hidden tests: <n> of <n> passed`
- some failed: `hidden tests: <p> of <n> passed; failing: <name>, <name>` (AC-286.3)
- fault: `could not grade: <error>`

### Benchmark run (`cplat platform runs benchmark <quick-task|build|ship>`)

Order inside the pass, after every step ended `done`:

1. `new_pr(repo, state, keep) -> int | None` (the lowest new PR number in `state` `open` or `merged`); none → outcome `failed`, `result_check` `no new <state> PR in <repo>`, `grade` `null`, nothing graded (AC-286.3).
2. `grade = runs_bench_grade.grade(workflow, task, repo, pr, state)`; `error` → `failed`, check `could not grade: <error>`; any failing test → `failed`, check `hidden tests: <p> of <n> passed; failing: …`; else `done`.
3. After the pass (also when a step failed): `runs_bench_grade.exposed(clone, since)` with `since` the epoch at run start; any evidence → outcome `failed`, `result_check` `hidden tests exposed: <first evidence>` (wins over 1 and 2).
4. `--recall` only after a `done` grade, unchanged.

Record (`benchmark` section, added keys): `"grade": <object> | null` for the three graded workflows; absent for all others. Output: the existing first line (which ends `; <result_check>`), then `  <grade_line>` when a grade exists.

### `--check-reference` (AC-286.5)

`cplat platform runs benchmark <quick-task|build|ship> --check-reference`: no `runs.start`, no trust check, no reset, no pin check of the remote `main`. Two fresh checkouts of `sample.rev` (tempdirs); `git apply <hidden>/reference.patch` in one; `run_tests` in both with `GRADE_LIMIT_S` each. Output, exit 0:

```
<workflow>: reference <p> of <n> passed; unmodified sample <q> of <n> passed
```

Exit 1 adds one line: `<workflow>: the reference fails <name>, <name>` and/or `<workflow>: the unmodified sample passes every hidden test`; a fault prints `<workflow>: could not check: <reason>`. Another workflow with `--check-reference` is a `PlatformError` (`benchmark <w> has no hidden tests`); `--check-reference` with `--repeat`, `--arm` or `--compare-validation` is refused.

### `--repeat N` (AC-286.6)

`--repeat N` with N outside 1..5: `PlatformError("--repeat takes 1 to 5 runs, not <N>")` right after argument parsing, before any git call or record. With `--repeat` given, after the last run:

```
benchmark <w> x<N>: pass^<N> yes|no, pass@<N> yes|no, <c> of <N> runs passed; tokens median <m> (spread <lo> to <hi>)
```

Exit 0 only when every run is `done`. Without `--repeat` the output is as today.

### `bench_trials` (pure)

```python
@dataclass
class Judged:
    workflow: str
    k: int
    run_ids: list[str]        # newest first, at most k
    outcomes: list[str]
    tokens: list[int]         # of the judged runs that have tokens
    @property passed -> int   # outcomes == "done"
    @property pass_all -> bool   # len(run_ids) == k and passed == k
    @property pass_any -> bool   # passed > 0

def newest(records: list[dict], k: int) -> list[dict]          # by ended_at, else started_at, descending
def spread(values: list[int]) -> tuple[int, int, int] | None   # (median, low, high); None when empty
def summary_line(j: Judged) -> str      # "<w>: pass^<k> yes|no, pass@<k> yes|no (<c> of <k> passed; runs <id>, <id>)"
def zero_hint(w: str, k: int) -> str    # "0 of <k> passed: check the task with cplat platform runs benchmark <w> --check-reference"
def token_change(mine: list[int], ref: list[int], limit: float = 1.5) -> TokenChange
def repeat_line(w: str, outcomes: list[str], tokens: list[int]) -> str
```

`TokenChange`: `fail: bool`, `mine: (median, low, high) | None`, `ref: (median, low, high) | None`, `line: str`. `fail` only when both sides exist, `mine.median > limit × ref.median` and `mine.median − ref.median > max(mine.high − mine.low, ref.high − ref.low)` (A10). `line`: `tokens: median <m> (<lo> to <hi>) vs <REF> median <rm> (<rlo> to <rhi>): no change` when the difference is within the larger spread, else `…: +<d> (+<pct>%)` / `…: -<d> (-<pct>%)`; no REF runs: `tokens: median <m> (<lo> to <hi>); no baseline runs`. The gate prefixes the workflow and puts the REF version in.

### Eval gate (`cplat platform eval-gate [--base REF] [--workflow W …] [--trials K] [--json]`)

- `--trials K`, K in 1..5 (default 1); outside: `PlatformError("--trials takes 1 to 5, not <K>")` before any record is read. It sets K for each graded workflow asked; other workflows always judge one record.
- `GRADED = ("quick-task", "build", "ship")`, `RELEASE_TRIALS = {"quick-task": 3, "build": 3}`.
- `verdict_runs(..., trials: dict[str, int] | None = None, judged_out: dict[str, Judged] | None = None)`, `gate(..., trials=None)`, `check(..., trials=None)`; `Gate` gains `judged: dict[str, Judged]` and `tokens: dict[str, TokenChange]`.

For a graded workflow `w` with K trials, candidates are the records of the tree (as today: commit, not dirty, same `plugins/` tree) **with a `benchmark.grade` object** and, for a model change, carrying every changed family's new ID (AC-286.7):

| Situation | Failure line |
|---|---|
| k < K candidates, K − k ≥ 2 | `<w>: <k> of <K> graded runs with these prompts; run cplat platform runs benchmark <w> --plugins plugins --reset-first --repeat <K-k>` |
| k < K candidates, K − k = 1 | `<w>: <k> of <K> graded runs with these prompts; run cplat platform runs benchmark <w> --plugins plugins --reset-first` |
| K = 1, newest not `done` | unchanged: `<w>: the last benchmark with these prompts ended <outcome> (run <id>); fix the prompts and run \`…\` again` |
| K > 1, not all K newest `done` | `summary_line(...)`, plus `; ` + `zero_hint(...)` when none passed (AC-286.8) |
| K = 1, tokens | unchanged 1.5× rule against REF's median |
| K > 1, tokens | `<w>: tokens median <m> is more than 1.5× the <REF> median <rm> and outside the larger spread <s>; make the prompts leaner or explain it in the release` when `TokenChange.fail` (AC-286.9) |

`passed[w]` is the run id (K = 1) or the K ids joined by `, ` (K > 1). The old `did not run on <family>` line stays for `injection` only.

Text output: for each graded workflow judged with K > 1 that passed, `OK: <summary_line>`; a failing one shows as `FAIL: <summary_line>…`. For each workflow judged with K > 1 that reached the token check, `<w> <TokenChange.line>`.

`--json` adds:

```json
"workflows": {
  "quick-task": {"trials": 3, "passed": 3, "pass_all": true, "pass_any": true, "run_ids": ["r3", "r2", "r1"],
                 "tokens": {"median": 1200000, "low": 1100000, "high": 1300000},
                 "ref_tokens": {"median": 1000000, "low": 900000, "high": 1250000}}
}
```

One entry per asked workflow that was judged; `tokens` / `ref_tokens` are `null` when that side has no runs.

`release_benchmarks(repo, *, rev="origin/main", trials=RELEASE_TRIALS, records=_records) -> list[str]`: never raises; when the gate passed, one line per judged workflow:

```
Benchmark: <w> pass^<K> yes, pass@<K> yes (runs <id>, <id>, <id>)
```

### Release (`cplat platform release`, AC-286.8)

`_preflight` calls `evalgate.check(repo, trials=evalgate.RELEASE_TRIALS)`; the failure message is unchanged in form (`eval gate: … ; <failures>`). `_prepare` appends `evalgate.release_benchmarks(repo, rev="origin/main")` lines to the PR body when `--skip-eval` was not given and lines exist, after the `Models:` lines.

## Data

Run record, `benchmark` section: `grade` (object as above, or `null`) for `quick-task`, `build`, `ship`. No other field changes; older records stay valid and count as ungraded.
