# Design — 238 Flaky platform tests are recorded and quarantined and shards balanced by duration

## Decisions

- **One plan per ci run.** A new job `shard-plan` reads the quarantine list (open `flaky` issues) and the recorded durations once and uploads them as the artifact `cplat-test-plan`. All 4 shards and the `quarantined tests` job split the suite from that one file. If each job read GitHub itself, an issue closed in the middle of a run would make a test run twice or nowhere (AC-238.4, AC-238.5, AC-238.6). `shard-plan` runs in parallel with `changes` and always exits 0. A missing or unreadable plan file means no durations and no quarantine, so the suite runs round-robin with every test blocking.
- **The split is greedy longest-first (LPT) over durations in whole centiseconds.** Tests are sorted by (estimate descending, node id). Each one goes to the shard with the smallest running total, the lower index winning a tie. Integer sums make the split the same on every worker and every shard (AC-238.6). LPT keeps the longest shard at or below the mean plus the longest single test. With the real suite (longest test ≤ 120 s, the spec 185 timeout, against a mean shard of well over 1200 s) that is below 1.1 × the mean. A suite whose longest test exceeds 0.1 × the mean cannot meet the bound with any split, so acceptance fixtures stay inside it.
- **The rerun happens in the shard's own step** (A1). `scripts/ci-rerun.py` runs straight after pytest and reruns each failed test in its own serial pytest process (`-n 0`). Serial means low load, the condition under which the timing tests pass. Exit code 0 of that process means `flaky`. A separate process per test avoids mapping JUnit names back to node ids. Five process starts cost at most about 25 s.
- **Filing runs in the existing `platform-tests-cover` job**, which already downloads every shard report. That job gets `issues: write`, the only `issues: write` in any workflow. The filing step has `continue-on-error: true` and the script always exits 0, so the result of `ci-success` does not depend on it (AC-238.3).
- **The `quarantined tests` job is always green.** Every step has `continue-on-error: true` and the job is not in `ci-success`'s `needs`. A red job would make `cplat pr wait` stop at the first red check, and this spec leaves `cplat pr wait` unchanged (non-goal).
- **The spec 088 cap in CI counts on GitHub, not in a local ledger.** A CI runner keeps nothing between runs, so the "one machine" of AC-088.14 is the `ci` workflow. The count is the issues labelled `auto-filed` and `flaky` created in the last 24 h. CI has no run store, so a capped or failed filing is not kept pending. The next run where the test is flaky files it again, and the log says `not filed: <reason>`. Deduplication, `Seen again after #<n>` and `wontfix` suppression are spec 088's code unchanged (`autoissue._file`).
- **The signature is `raw_signature("flaky", test_id)`** (not normalised). The test id alone decides it, as AC-238.2 requires; normalising would replace the digits in parametrised ids and merge distinct tests. `citests.signature` computes the same value with only `hashlib`, so the pytest plugin does not import `autoissue`. A test pins that the two are equal.
- **The retro reads public ci artifacts** (note 3). Every ci run that reran a test uploads `cplat-ci-reruns` (35 days). `retro_flaky` lists and downloads them, the way `retro_suite` reads `cplat-suite-time`. One call to the workflow-runs API per week tells "no ci runs" (`no data for this week`) apart from "ci ran, nothing rerun" (zeros). Quarantined counts and issue numbers come from the `flaky` issues (state all).
- **Durations are a separate record** (note 2): `cplat-test-durations` is uploaded by every push run on main. The plan job takes the newest one belonging to a successful `ci` run on main (A6). The dependency map and trace files of spec 212 are not touched.
- **AC-238.8 is read from `cplat platform runs report --since 14 --repo ika100/sdlc-foundry`.** The report gets a `pr_wait_outcome` block with the two figures, and the retro section supplies the weekly flaky share. The result is written into the spec after the 14 days.
- ADR (to create with `cplat adr add flaky-tests-rerun-and-quarantine --decision "The platform CI reruns up to 5 failed tests once in the shard, files a test that passes on the rerun as a flaky issue, and quarantines it while that issue is open"`): this rule outlives the spec and applies to every future platform test.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/citests.py` | stdlib only: `signature`, `title`, `load_plan`, `split`, `tail`, constants | new |
| `tests/cplat/sharding.py` | `--shard-plan`, `--quarantined`; quarantine filter, duration split, new report fields | changed |
| `scripts/check-shards.py` | coverage including the quarantined job's report (shard 0) | changed |
| `scripts/ci-rerun.py` | header lines, rerun of 1–5 failed tests, verdict lines, exit code | new |
| `scripts/ci-shard-plan.py` | writes `shard-plan.json` (quarantine + durations) | new |
| `scripts/cplat/autoissue.py` | kind `flaky`, label `flaky`, `Draft.title`, `Draft.comment_lines`, `file_once(..., cap_count=)` | changed |
| `scripts/cplat/flakyissue.py` | the flaky draft, the GitHub cap count, `file_flaky` | new |
| `scripts/ci-flaky.py` | `file`, `record`, `quarantine-log` subcommands for the ci workflow | new |
| `.github/workflows/ci.yml` | jobs `shard-plan`, `quarantined-tests`; shard and cover steps; permissions | changed |
| `scripts/cplat/retro_flaky.py` | the retro section "Flaky tests" | new |
| `scripts/cplat/retro.py`, `retro_report.py` | pass and render the section | changed |
| `scripts/cplat/runs_report.py` | `pr_wait_outcome` (AC-238.8) | changed |

## Contract

### `citests` (scripts/cplat/citests.py)

```python
RERUN_LIMIT = 5
BALANCE = 1.1
NO_DURATIONS = "no recorded durations: round-robin split"
NO_QUARANTINE = "quarantine list unavailable: all tests blocking"
TITLE_PREFIX = "[auto] flaky test: "            # 19 characters
def signature(test_id: str) -> str              # "flaky:" + sha256(test_id.encode()).hexdigest()[:16]
def title(test_id: str) -> str                  # TITLE_PREFIX + id; id longer than 81 -> "…" + id[-80:]; len <= 100
def tail(text: str, n: int = 40) -> str         # last n lines, trailing whitespace stripped
def load_plan(path: str | Path | None) -> Plan  # never raises: a missing/unreadable file -> Plan(None, None, [NO_DURATIONS, NO_QUARANTINE])
@dataclass
class Plan:
    durations: dict[str, float] | None          # None: round-robin
    quarantine: dict[str, int] | None           # signature -> issue number; None: unavailable (all blocking)
    notes: list[str]                            # NO_DURATIONS and/or NO_QUARANTINE when they apply
def split(node_ids: list[str], durations: dict[str, float] | None, total: int) -> tuple[list[list[str]], list[float] | None]
    # durations None or empty -> round-robin as spec 112 (k % total), estimates None
    # else LPT in centiseconds; unknown id -> median of all recorded values; returns (shards, estimate_s per shard)
```

### `shard-plan.json` (artifact `cplat-test-plan`, written by `scripts/ci-shard-plan.py`)

```json
{"schema": 1,
 "quarantine": {"flaky:0123456789abcdef": 1240},
 "durations": {"tests/cplat/test_a.py::test_x": 1.23},
 "durations_source": {"run_id": "123", "sha": "abc…"},
 "notes": []}
```

`quarantine` is `null` when the issues cannot be read, and `notes` then holds `NO_QUARANTINE`. `durations` is `null` when no recorded durations can be read, and `notes` then holds `NO_DURATIONS`. `scripts/ci-shard-plan.py --repo R --out PATH` prints each note and one line `quarantined: <n> tests (<#a>, <#b>, …)` or `durations: <n> tests from run <id>`, and always exits 0.

- Quarantine: `autoissue.GhTracker().open_issues(R, ["flaky"])`. An issue counts when its body has the line `^Signature: (flaky:[0-9a-f]{16})$`, and the lowest issue number wins for a signature. A `TrackerError` means unavailable.
- Durations: `gh api repos/R/actions/workflows/ci.yml/runs?branch=main&event=push&status=success&per_page=10`. Walk the runs newest first through `gh api repos/R/actions/runs/<id>/artifacts?name=cplat-test-durations`, and download the first unexpired one with `gh run download <id> -R R -n cplat-test-durations -D <tmp>`. Any failure, or no such run, means `null`.

### pytest options (tests/cplat/sharding.py)

- `--shard I/N --shard-plan PATH`: collect, drop the tests whose `citests.signature(nodeid)` is in `quarantine`, then `split` the rest. Without `--shard-plan` the behaviour is exactly today's.
- `--quarantined --shard-plan PATH --shard-report PATH`: run only the quarantined tests. The report has `"shard": 0`, and `total` is 4.
- Report (`--shard-report`), today's keys plus:

```json
{"shard": 2, "total": 4, "collected": ["…full sorted collection, quarantine included…"], "ran": ["…"],
 "wall_s": 512.3, "slowest": [{"id": "…", "s": 9.1}],
 "split": "duration", "estimate_s": 1834.2, "notes": [],
 "quarantined": ["tests/cplat/test_t.py::test_timing"], "quarantine_issues": {"tests/cplat/test_t.py::test_timing": 1240},
 "failed": {"tests/cplat/test_b.py::test_y": "<last 40 lines of the first failing phase's longrepr>"},
 "durations": {"tests/cplat/test_b.py::test_y": 2.5}}
```

`split` is `"duration"` or `"round-robin"`, and `estimate_s` is `null` for round-robin. A test counts in `failed` when any phase of it reports failed; that includes a pytest-timeout of spec 185 and a setup error. Under xdist the workers send `shard_estimate`, `shard_split` and `shard_notes` through `workeroutput`.

### `scripts/ci-rerun.py --report PATH --exit-code RC -- <pytest argv…>`

1. Header, printed first: `shard I/4: <ran> of <collected> tests, estimated <x.y> s` (duration split), or `shard I/4: <ran> of <collected> tests` followed by `no recorded durations: round-robin split`. Then each other note, for example `quarantine list unavailable: all tests blocking`.
2. RC 0 → exit 0. RC ≠ 1, an unreadable report, or an empty `failed` → exit RC (1 when RC is 0 but the report is unreadable) with no rerun.
3. More than 5 entries in `failed` → print `no rerun: <n> tests failed (more than 5)`, exit 1.
4. Otherwise run `<pytest argv…> -n 0 -p no:cacheprovider <id>` once per id, sorted. Test ids are relative to pytest's root folder (`tests/cplat`, set by its `pytest.ini`), so the shard report records that folder as `root` (relative to the folder pytest was started in, `""` for the same folder) and the rerun passes `<root>/<id>`; the working folder stays the repo root, where `requirements-test.txt` is read. Without `root` the id is passed as it is. Exit 0 means `flaky`; anything else means `failed`.
5. Write `"rerun": [{"id": "…", "result": "flaky"|"failed", "tail": "<from failed>"}]` into the report. The **last lines** of the output are one per rerun test, sorted by id: `flaky <id>` or `failed <id>`. Exit 0 iff all are `flaky`, else 1.

### `scripts/check-shards.py`

Today's rules, plus these:

- A report with `"shard": 0` is the quarantined job's report.
- Shard 0 is required when any report has a non-empty `quarantined`. Its absence is `missing report for the quarantined tests job`.
- All reports must agree on `quarantined`; otherwise `shard reports disagree on the quarantined tests`.
- Every collected test ran in exactly one of shards 0..N (`<id>: ran in no shard` / `<id>: ran in shards 0, 3`).
- The OK line is `OK: <n> tests ran in exactly one of 4 shards or the quarantined tests job`.
- Suite time ignores shard 0.
- Exit codes are unchanged: 0, 1 findings, 2 unreadable.

### Filing (`autoissue`, `flakyissue`, `scripts/ci-flaky.py`)

`autoissue` changes:

- `KINDS` gains `"flaky"`.
- `KIND_LABELS["flaky"] = ["bug", "flaky"]`, so the labels are `triage`, `auto-filed`, `bug`, `flaky`.
- `EXTRA_LABELS["flaky"] = ("fbca04", "A platform test failed and passed on its rerun (spec 238)")`.
- `SIGNATURE_LINE` accepts `flaky`.
- `Draft.title: str | None = None` is used verbatim when set.
- `Draft.comment_lines: list[str] | None = None` replaces the bullet lines under `**Occurrence <n>** of \`<sig>\``.
- `file_once(draft, *, cap_count: Callable[[str, float], int] | None = None, timeout=TIMEOUT_S, cap=CAP, window=WINDOW_S) -> tuple[Outcome, str]` returns the outcome and the not-filed reason (`""` when filed). It does no run-store record and no idempotency check. With `cap_count` set, `cap_count(repo, window)` replaces the local ledger count, and nothing is written to the ledger.
- `file()` behaves as today.

`flakyissue`:

```python
def draft(test_id: str, shard: int, sha: str, run_url: str, run_id: str, failure: str) -> autoissue.Draft
    # kind flaky, signature citests.signature(test_id), title citests.title(test_id), repo autoissue.default_repo(),
    # reason f"flaky test: {test_id} failed and passed on its rerun at the same commit", command "pytest tests/cplat",
    # phase f"shard {shard}/4", evidence citests.tail(failure), run_id, shape "platform", environment [],
    # sections [("Test", f"- test id: `{test_id}`\n- shard: {shard}/4\n- commit: {sha}\n- ci run: {run_url}")],
    # comment_lines [f"- date: {YYYY-MM-DD}", f"- commit: {sha}", f"- ci run: {run_url}"]
def github_cap_count(repo: str, window: float) -> int
    # gh api -X GET search/issues -f q="repo:<repo> is:issue label:auto-filed label:flaky created:>=<now-window, ISO Z>" -> total_count
def file_flaky(d: Draft) -> tuple[str, str]   # (line, result); never raises
```

`scripts/ci-flaky.py file REPORT...` reads the `rerun` entries with result `flaky` from every report. For each one it prints one line:

- `<id>: filed <url> new`
- `<id>: filed <url> +1`
- `<id>: not filed: suppressed by #<n> (wontfix)`
- `<id>: not filed: <reason>`

It always exits 0. Its environment: `GITHUB_SHA`, `GITHUB_RUN_ID`, `RUN_URL`, `GH_TOKEN`, and `FORK=true|false`. With `FORK=true` nothing is called, and each test gets `not filed: pull request from a fork has a read-only token`.

`scripts/ci-flaky.py record REPORT... --durations-out PATH --reruns-out PATH` writes two files and exits 0:

- `durations.json`, always: `{"schema": 1, "sha", "run_id", "durations": {id: s}}`, the union over all reports.
- `reruns.json`, only when at least one test was rerun: `{"schema": 1, "sha", "run_id", "event", "reruns": [{"id", "shard", "result"}]}`.

`scripts/ci-flaky.py quarantine-log REPORT` prints `quarantined tests: <n>`, then one line `#<issue> <passed|failed> <id>` per quarantined test, and exits 0. A test that did not run counts as `failed`.

### Workflow (`.github/workflows/ci.yml`)

- `shard-plan` ("plan cplat shards"): no `needs`, `permissions: {contents: read, issues: read, actions: read}`, runs `ci-shard-plan.py` with `GH_TOKEN: ${{ github.token }}`, and uploads `cplat-test-plan` (1 day).
- `platform-tests`: `needs: [changes, shard-plan]`, `if: ${{ !cancelled() && needs.changes.outputs.code == 'true' }}`. It downloads `cplat-test-plan` with `continue-on-error: true`. One step runs `set +e; pytest … --shard N/4 --shard-plan shard-plan.json --shard-report shard-N.json; rc=$?; set -e; python3 scripts/ci-rerun.py --report shard-N.json --exit-code "$rc" -- uv run --with-requirements requirements-test.txt pytest`. The artifact upload is unchanged.
- `quarantined-tests` ("quarantined tests"): same `needs`/`if`, the same setup steps, every step `continue-on-error: true`. It runs `pytest tests/cplat -q -n auto --quarantined --shard-plan shard-plan.json --shard-report shard-q.json`, then `ci-flaky.py quarantine-log shard-q.json`, and uploads `cplat-shard-q`. It is not in `ci-success`'s `needs`.
- `platform-tests-cover`:
  - `needs: [changes, platform-tests, quarantined-tests]`, `permissions: {contents: read, issues: write}`.
  - Steps: check-shards (unchanged command), then `ci-flaky.py file shards/*.json` (`if: always()`, `continue-on-error: true`, env `FORK: ${{ github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name != github.repository }}`), then `ci-flaky.py record`.
  - Uploads: `cplat-test-durations` (push to main, 14 days), `cplat-ci-reruns` (whenever `reruns.json` exists, 35 days), and `cplat-suite-time` as today.

### Retro section (`retro_flaky`)

`fetch(repo, since: date) -> dict`:

- `{"runs": [{"run_id", "created_at", "data": <reruns.json>}], "ci_runs": {week: int}, "issues": [{"number", "state", "created_at", "closed_at", "body"}]}`.
- Sources:
  - artifacts `cplat-ci-reruns` via `retro_github.gh(["api", "--paginate", "repos/<repo>/actions/artifacts?name=cplat-ci-reruns&per_page=100"])` and `gh run download`;
  - one `gh api "repos/<repo>/actions/workflows/ci.yml/runs?created=<mon>..<sun>&per_page=1"` per week (`total_count`);
  - `gh api --paginate "repos/<repo>/issues?labels=flaky&state=all&per_page=100"`.
- Raises `FlakyError(reason)`.

`section(week, data) -> dict`:

```json
{"weeks": [{"week": "2026-W51", "ci_runs": 140, "rerun": 9, "flaky": 6, "failed": 3, "flaky_share": 0.667, "quarantined_end": 2},
           {"week": "2026-W50", "ci_runs": 0}],
 "top": [{"id": "…", "flaky": 3, "previous": 1, "issue": 1240}],
 "unavailable": null}
```

- `flaky_share` is `null` when `rerun` is 0.
- `quarantined_end` counts the issues with a `flaky:` signature line that are open at the week's end (`created_at` < end and (`closed_at` null or ≥ end)).
- `top` holds the 5 most-flaky ids of the covered week, by (count desc, id). `issue` is the lowest open issue number for `citests.signature(id)`, else the newest closed one, else `null`.
- `unavailable(reason)` has the same shape as `retro_suite`.

`render(sec)` produces `## Flaky tests`:

- The covered week's figures, each with the previous week's value: `rerun tests: 9 (previous 4)`, `flaky: 6 (3)`, `failed: 3 (1)`, `flaky share: 66.7 % (75.0 %)`, `quarantined at week end: 2 (1)`.
- Then `Most often flaky:` with up to 5 lines `  1. <id>: 3 (previous 1), #1240`.
- A week with `ci_runs` 0 shows `no data for this week` in place of its figures.
- `not available: <reason>` when unavailable.
- `retro_report.build(..., flaky=…)` stores it under `flaky`, and the private render appends it after the suite-time section.

### `runs_report.pr_wait_outcome` (AC-238.8)

`aggregate_pr_wait_outcome(kept) -> {"waits": n, "unsettled_share": float | None, "success_p90_min": float | None}`:

- It covers the pr-wait records with a result. `unsettled_share` = (waits − green − merged) / waits.
- `success_p90_min` is the p90 (nearest-rank, as in `aggregate_lands`) of `ended_at − started_at` in minutes over the green and merged waits.
- JSON key: `pr_wait_outcome`. Text line after `pr-wait results:`: `pr-wait outcome: <x.x> % neither green nor merged (n=<n>), p90 of green or merged waits <m.m> min`. It reads `none` without waits.
