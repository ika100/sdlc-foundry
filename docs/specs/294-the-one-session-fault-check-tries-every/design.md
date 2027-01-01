# Design — 294 The one-session fault check tries every fault it can

## Decisions

- **The one-session fault check gets its own module; today's check is not touched.** `mutation.mutate(..., all_tests=True)` hands over to `faultcheck.run`, and every line of today's path in `mutation.mutate` (90 s, traced tests, `MAX_MUTANTS`, `run_tests`, `render`) stays as it is (AC-294.5). The two share only the fault finder (`changed_lines`, `mutants`, `_splice`, `_drop_pyc`).
- **Two stages per fault: the tests that reach the file first, the whole fast suite only for a fault still alive (note 1).** "Reaching" is static: the test files whose imports name the mutated module. This needs no coverage tool (the platform repo has no `pytest-cov`) and costs nothing per round. It may miss a test that reaches the module indirectly; that only costs time, never strictness, because a fault is a survivor only after the whole suite passed with it, and caught only when a test failed or hung (AC-294.2). A fault whose stage 1 fails is caught in seconds; that is where the time for ~150 faults comes from.
- **Faults still run one after another (note 2).** No parallel copies: suites with a shared Postgres would see each other's data, and each copy would need its own devbox environment.
- **The hang limit follows the suite (note 5).** A fault's test run counts as hung (caught) only after `max(120 s, 2 × the baseline run of the whole suite)`, so a suite slower than 120 s no longer makes every fault look caught. A run cut off by the 30-minute limit before its hang limit counts as not tried (AC-294.2). The baseline itself may use the whole time limit; when it does not finish, nothing is tried (`0 of <m>`).
- **A fault is found again by a key, not by its line (note 4).** `key = sha1(file, kind, the node's source text, the stripped text of its line, occurrence index among equal keys in the file)[:16]`. A line that moved keeps its key; an edited line gets a new one and is tried as a new fault.
- **Taking over a `caught` needs the test file that caught it (note 3).** Stage runs parse the first `FAILED`/`ERROR` node id of pytest's summary; its file is recorded as `by`. A fault caught by a hang, or with no node id in the output, has `by: null` and is tried again in the next round.
- **Order of a round:** the earlier round's survivors that still exist (file, line order); then the first fault of each changed file that has no taken-over fault and no earlier survivor; then the rest in rotation over the files (sorted), each file in line order. In a first round this makes the first `f` tries one per file, so AC-294.1's every-file clause holds whenever `n ≥ f`. In a later round AC-294.3's survivors-first comes before it: should the earlier survivors alone use up the time limit, a changed file without a survivor and without a taken-over fault can stay untried. AC-294.3 is the more specific criterion and the case needs a slow suite with many survivors; the line still states `n of m`.
- **One place for the time limit (note 6).** `mutation.ONE_SESSION_BUDGET = 1800` is the only constant; `ONE_SESSION_MAX`, `onesession_state.FAULT_MAX` and `FAULT_BUDGET` go away, and the driver passes `limit=None, budget=mutation.ONE_SESSION_BUDGET`. `--max` is ignored with `--one-session`.
- **The reviewer prompt groups survivors by line and states the `not observable` rule in code** (`onesession_review.RULES`), so `plugins/svc/agents/reviewer.md` stays unchanged and the `test-review` benchmark is not triggered (as in spec 292).
- **ADR-181 is amended in its one sentence** ("at most 20 faults in 1,800 s" → "every possible fault within 1,800 s per round, the reaching tests first"); the decision of the ADR is unchanged, so no new ADR.
- **The acceptance tests of AC-292.5 move to AC-294.1** (note 7). They live in `tests/cplat/test_292_fault.py` and `tests/cplat/test_292_drive.py`, which are acceptance test files: the tester of this spec moves or rewrites them; coders do not edit them.
- Notes 1 to 8 are followed; no note is departed from.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/faultcarry.py` | fault keys, setup-file rule, take-over and the order of a round (pure, no I/O but `git diff --name-only`) | new |
| `scripts/cplat/faultcheck.py` | the one-session run: all faults, reaching tests, two stages, hang limit, result dict, the AC-294.1 line | new |
| `scripts/cplat/mutation.py` | `all_tests` hands over to `faultcheck.run`; `run_suite` seam; `mutants(limit=None)`; `prior` on `mutate`/`mutate_copy`; `one_session_line` delegates; CLI | changed |
| `scripts/cplat/onesession_review.py` | survivors sorted and grouped by line with source text, `not tried again`, the `not observable` rule, verification rows in the same order | changed |
| `scripts/cplat/onesession_drive.py` | passes the earlier round's faults as `prior`, no maximum, stores the full fault record, `carried` on the run record | changed |
| `scripts/cplat/onesession_state.py` | `FAULT_MAX` and `FAULT_BUDGET` removed | changed |

## Contract

### Words

`m` = every fault of today's kinds on the changed source lines (no maximum). `n` = faults tried this round plus faults taken over. `c` = faults caught this round plus faults taken over. `k` = faults taken over.

### The line (AC-294.1, AC-294.3) — `mutation.one_session_line(result) -> str`

| Case | Line |
|---|---|
| `n == m` | `fault check: <n> of <m> faults tried, <c> caught` |
| `n < m` (time limit, red baseline, baseline cut off) | `fault check incomplete: <n> of <m> faults tried, <c> caught` |
| no changed source line to mutate | `fault check skipped: no changed source line` |
| `k > 0` | either of the first two, followed by ` (<k> from an earlier round)` |

A red baseline gives `fault check incomplete: 0 of <m> faults tried, 0 caught` and takes nothing over. The line is used verbatim in `verification.md` (first line under `## Fault check`), the PR body's `**Build path:**` line, the PR summary, `one-session wait` and the ship report; no line and no score stops the build.

### Seams (tests replace them)

```python
@dataclass
class SuiteRun:
    passed: bool | None          # True green, False a test failed, None ran out of its timeout
    failed: str | None = None    # test file of the first FAILED/ERROR node id in the output, else None

def mutation.run_suite(root: Path, files: list[str], timeout: float) -> SuiteRun | bool | None
    # `devbox run test-fast -- <files> -x -q -p no:cacheprovider`; files == [] is the whole fast suite.
    # A replacement may return a plain bool | None; it is read as SuiteRun(value, None).
mutation.clock                   # as today
mutation.prepare                 # as today
```

The one-session path calls only `run_suite`; today's path calls only `run_tests` (unchanged).

### `mutation.mutate(root, spec_id, base="origin/main", limit=MAX_MUTANTS, budget=BUDGET, all_tests=False, prior=None) -> dict`

Unchanged without `all_tests`. With `all_tests=True` it returns `faultcheck.run(root, spec, shape, base, budget, prior)`; `limit` is ignored. `mutate_copy(..., all_tests=False, prior=None)` passes `prior` through. `prior` is `{"commit": "<sha>", "faults": [<fault record>, …]}` of the earlier round, or `None`.

### `faultcheck.run` — one round

1. Unknown shape → `{"status": "skipped", "reason": …}` as today. Every fault: `mutation.mutants(root, changed_lines(...), limit=None)`, sorted by file, line, column, keyed (`faultcarry.key`). None → `status: skipped`, `reason: "no changed source line to mutate"`.
2. Baseline: `run_suite(root, [], timeout=budget)`, timed. `False` → `status: error`, reason `the fast test suite fails before any fault`; `None` → `status: error`, reason `the fast test suite did not finish within <budget> s`; both with `tried 0, caught 0, carried 0`. Else `hang = max(mutation.TIMEOUT, 2 × baseline seconds)`.
3. `queue, carried = faultcarry.plan(faults, prior, changed, setup_changed)`; `changed` = `git diff --name-only <prior.commit> HEAD` (empty set without a prior; when git cannot diff the commit, nothing is taken over).
4. For each fault of the queue while `left = deadline - clock() >= MIN_RUN`: splice it in; stage 1 with `faultcheck.reaching_tests(root, shape, file)` when that list is not empty, `timeout = min(hang, left)`; `passed is False` → caught, `by = failed`; `None` with `timeout == hang` → caught, `by = None`; `None` cut by the limit → not tried, stop. Stage 1 green or skipped → stage 2 `run_suite(root, [], min(hang, left'))` with the same three outcomes, `True` → survivor. The file is always restored and its bytecode dropped.
5. An earlier survivor left in the queue when the time ran out keeps `result: "survivor"` with `not_tried_again: true` (not counted in `n`); every other fault left is `untried`.

`reaching_tests(root, shape, rel) -> list[str]`: test files of `spec.repo_test_globs` (`mutation._is_test_file`, never `conftest.py`) whose `import`/`from … import` statements (parsed with `ast`) name the module: for `scripts/cplat/x.py` the name `x`; for `src/pkg/a/b.py` the dotted name `pkg.a.b`, a name below it, or `from pkg.a import b`. Sorted.

Result (keys of today kept so `render` and `--json` still work):

```json
{"spec": "<id>", "status": "done|error|skipped", "reason": "<only for error|skipped>",
 "selected": 150, "tried": 61, "caught": 55, "carried": 0,
 "mutants": 150, "tested": 61, "killed": 55, "score": 0.9, "budget_hit": true,
 "seconds": 1794, "budget": 1800, "baseline_seconds": 41, "hang": 120,
 "survivors": ["scripts/cplat/x.py:12 Lt → GtE"],
 "faults": [{"key": "3f9c2a71b0de4a11", "file": "scripts/cplat/x.py", "line": 12, "what": "Lt → GtE",
             "source": "if a < b:", "result": "caught|survivor|untried", "by": "tests/cplat/test_x.py",
             "carried": false, "not_tried_again": false}]}
```

`survivors` lists every fault with `result: "survivor"` (including `not_tried_again`) as `<file>:<line> <what>`, sorted by file and line. `faults` is in file, line, column order.

### `faultcarry`

```python
SETUP_FILES = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "devbox.json")
def key(file: str, what: str, segment: str, line_text: str, occurrence: int) -> str
def keyed(root: Path, found: list[Mutant]) -> list[dict]       # fault records (key, file, line, what, source, result "untried") in file/line/col order
def is_setup_file(path: str, test_roots: list[str]) -> bool    # any conftest.py; a non-test .py under a test root; SETUP_FILES at the repo root
def test_roots(globs: list[str]) -> list[str]                  # the literal leading directories of the test globs, e.g. ["tests/"]
def plan(faults: list[dict], prior: dict | None, changed: set[str], setup_changed: bool) -> tuple[list[dict], list[dict]]
```

`plan`: an earlier record with the same key and `result: "caught"` is taken over (`carried: true`, `result: "caught"`, its `by` kept) when its `by` is set, neither `file` nor `by` is in `changed` and `setup_changed` is false. Queue: earlier survivors that still exist, in file/line order; then the first fault of each file that has neither a taken-over fault nor an earlier survivor; then the rest in rotation over the sorted files, each in line order.

### Reviewer input (AC-294.4)

`onesession_review.survivor_rows(survivors: list[dict]) -> list[dict]` sorts by `(file, line)` (stable: the fault order within a line) and sets ids `F1…` in that order. `Inputs.survivors: list[dict]`, each `{"id", "file", "line", "what", "source", "not_tried_again"}`; `build_inputs(repo, sp, base, checks, survivors: list[dict], changes)`. No maximum: every survivor goes in.

`## SURVIVORS` section (or `none`):

```
scripts/cplat/x.py:12  if a < b:
  F1 Lt → GtE
  F2 return value → None (not tried again)
scripts/cplat/y.py:3  return True
  F3 True → False
```

The survivor rule of `RULES` becomes: `A survivor is a fault the tests did not catch. Give each id its own verdict, also when several stand under one line. \`not observable\` holds only when no input, output, stored data or error could show the fault; give that reason. A doubtful one is a \`gap\`: a criterion needs a test that would catch it.` Judging is unchanged (AC-292.6): every listed id needs `gap` or `not observable` with a reason.

`render_verification(..., survivors: list[dict], ...)`: under `## Fault check`, the line, then one row per survivor in the same order: `| F1 <file>:<line> <what>[ (not tried again)] | <verdict> | <reason> |`. Judge labels are `F<n> <file>:<line> <what>`.

### Driver and records

- `_fault`: `prior` = the newest entry of the state's `commits` other than this commit whose `fault` holds `faults` (newest by `at`), as `{"commit": <that sha>, "faults": …}`; then `mutation.mutate_copy(repo, sp.id, base, limit=None, budget=mutation.ONE_SESSION_BUDGET, all_tests=True, prior=prior)`.
- Cached fault record per commit: `{"status": "done|incomplete|skipped", "selected", "tried", "caught", "carried", "line", "survivors": survivor_rows(…) (each also with "fault": "<file>:<line> <what>"), "faults": result["faults"]}`. `status --json` shows it under `last.fault`.
- Run record `one_session.fault`: `{"status", "selected", "tried", "caught", "carried"}`.

### `cplat spec mutate <id> --one-session`

No `--max`; `--budget` defaults to 1800. Text output: the AC-294.1 line, then `- <survivor>` per survivor. `--json`: the result dict. `--start` passes no `--max` with `--one-session`. Without the flag the command is as today (AC-294.5).
