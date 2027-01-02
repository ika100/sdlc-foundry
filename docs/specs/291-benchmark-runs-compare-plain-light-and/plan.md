---
spec_id: 291-benchmark-runs-compare-plain-light-and
shape: platform
spec_hash: ee6df9a972e1
summary: cplat platform runs compare runs qualified graded tasks in plain, light and full setups, isolated and neutral, and reports clear differences apart from noise, outside every gate
tasks:
  - id: t1
    title: Exact price lookup for a model ID
    files: [scripts/cplat/usage_cost.py, tests/cplat/test_usage_cost_291_unit.py]
    covers: [AC-291.2]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Run store parse drops comparison records and their children
    files: [scripts/cplat/runs_report.py, tests/cplat/test_runs_report_291_unit.py]
    covers: [AC-291.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Neutral-name word check
    files: [scripts/cplat/compare_neutral.py, tests/cplat/test_compare_neutral_unit.py]
    covers: [AC-291.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Candidate tasks, statements, hashes and prompts per setup
    files: [scripts/cplat/compare_tasks.py, scripts/cplat/benchmark/compare/tasks.json, scripts/cplat/benchmark/compare/build/statement.md, tests/cplat/test_compare_tasks_unit.py]
    covers: [AC-291.3, AC-291.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Hidden-test grader and reference check for comparison tasks
    files: [scripts/cplat/compare_grade.py, tests/cplat/test_compare_grade_unit.py]
    covers: [AC-291.1, AC-291.2, AC-291.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: headless --setting-sources and first-line spec refs
    files: [scripts/cplat/headless.py, scripts/cplat/budget.py, tests/cplat/test_headless_setting_sources_unit.py, tests/cplat/test_budget_spec_refs_unit.py]
    covers: [AC-291.3, AC-291.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: Loaded list, setup check, forbidden reads and end causes
    files: [scripts/cplat/compare_loaded.py, tests/cplat/test_compare_loaded_unit.py]
    covers: [AC-291.4, AC-291.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: due-dates candidate (statement, hidden tests, reference solution)
    files: [scripts/cplat/benchmark/compare/due-dates/statement.md, scripts/cplat/benchmark/compare/due-dates/hidden/conftest.py, scripts/cplat/benchmark/compare/due-dates/hidden/test_due_dates.py, scripts/cplat/benchmark/compare/due-dates/reference.patch]
    covers: [AC-291.1, AC-291.3]
    parallel_safe: true
    depends_on: [t4, t5]
    done: true
  - id: t9
    title: existing-change candidate on a private pypiserver copy, with adoption patch
    files: [scripts/cplat/benchmark/compare/tasks.json, scripts/cplat/benchmark/compare/existing-change/statement.md, scripts/cplat/benchmark/compare/existing-change/hidden/conftest.py, scripts/cplat/benchmark/compare/existing-change/hidden/test_yanked.py, scripts/cplat/benchmark/compare/existing-change/reference.patch, scripts/cplat/benchmark/compare/existing-change/adoption.patch]
    covers: [AC-291.1, AC-291.3, AC-291.6]
    parallel_safe: true
    depends_on: [t4, t5]
    done: true
  - id: t10
    title: Session setup and launch per setup, limits, PR lookup and reset
    files: [scripts/cplat/compare_session.py, tests/cplat/test_compare_session_unit.py]
    covers: [AC-291.1, AC-291.4, AC-291.6, AC-291.7]
    parallel_safe: true
    depends_on: [t4, t6]
    done: true
  - id: t11
    title: Comparison records, open comparison, spent cost and qualification
    files: [scripts/cplat/compare_records.py, tests/cplat/test_compare_records_unit.py]
    covers: [AC-291.2, AC-291.6, AC-291.11, AC-291.12]
    parallel_safe: true
    depends_on: [t2, t4]
    done: true
  - id: t12
    title: Comparison report and its JSON
    files: [scripts/cplat/compare_report.py, tests/cplat/test_compare_report_unit.py]
    covers: [AC-291.8, AC-291.9]
    parallel_safe: true
    depends_on: [t11]
    done: true
  - id: t13
    title: cplat platform runs compare command
    files: [scripts/cplat/runs_compare.py, scripts/cplat/runs.py, scripts/cplat/cplat.py, tests/cplat/test_runs_compare_unit.py]
    covers: [AC-291.1, AC-291.2, AC-291.7, AC-291.8, AC-291.11, AC-291.12, AC-291.13]
    parallel_safe: false
    depends_on: [t1, t3, t5, t7, t10, t11, t12]
    done: true
  - id: t14
    title: Docs and changelog fragment
    files: [scripts/cplat/benchmark/README.md, docs/run-records.md, docs/FOUNDRY-VS-PLAIN.md, docs/changelog.d/291-setup-comparison.added.md]
    covers: []
    parallel_safe: false
    depends_on: [t13]
    done: true
human_steps:
  - "Build spec 286 first: the build candidate uses its hidden tests and reference solution, and its reference check fails until 286 has merged."
  - "Create the private repo ika100-demo/todo-service (description: 'A small todo service') with one commit whose files are identical to ika100/todo-api@136a96f, no older history and no PRs; check the name and description have none of the words of AC-291.13."
  - "Create the private repo ika100-demo/package-index (description: 'A small Python package index') from pypiserver/pypiserver with its upstream history up to the commit pinned in scripts/cplat/benchmark/compare/tasks.json."
  - "Before the first trial, add an exact entry for the --model ID to scripts/cplat/prices.json unless one exists (a prefix match no longer counts)."
  - "After the first trial run, read benchmark.loaded in its record: if it is 'loaded list unreadable' on the installed Claude Code version, stop and report it before spending more runs."
---

# Plan — 291 Benchmark runs compare plain, light and full setups

The design is in [design.md](design.md). It holds the contract (command, output lines, record, follow-ups, prompts, sessions, report) and the decisions; [ADR-193](../../adr/193-comparison-runs-stay-out-of-gates.md) covers the exclusion. Spec 286 must be built first (design, Decisions).

## t1 — Exact price lookup for a model ID

**Files:** scripts/cplat/usage_cost.py, tests/cplat/test_usage_cost_291_unit.py
**Covers:** AC-291.2
**Goal:** the comparison refuses a `--model` without its own price entry, and an older model's price is never used instead.

**Implementation notes:**
- Add `exact(prices: Prices, model: str) -> dict[str, float] | None`, which returns `prices.models.get(model)` and does no prefix match. `_lookup` stays as it is for every other caller.
- Unit test: `claude-opus-5-6` against a table with `claude-opus-5` gives `None`; an exact key gives its entry.

**Done when:** the unit tests pass; the AC-291.2 price refusal tests pass after t13.

## t2 — Run store parse drops comparison records and their children

**Files:** scripts/cplat/runs_report.py, tests/cplat/test_runs_report_291_unit.py
**Covers:** AC-291.10
**Goal:** no gate, baseline, report or retro counts a comparison or trial record, or a run started inside one (ADR-193).

**Implementation notes:**
- `parse(texts, comparisons: bool = False)`. With the default it removes: records of kind `comparison`; follow-ups whose `followup` starts with `comparison-`; and every record whose `parent` chain (transitively, within the parsed set) reaches a comparison record's `run_id` or a `comparison-run` follow-up's `run_id`. Malformed counts stay as they are.
- `comparison_ids(records, followups) -> set[str]`: the removed run ids, exported for a reader that does not use `parse`.
- Readers need no change: eval gate, release and rebaseline (through `evalgate._records`), `runs report` with and without `--benchmarks`, the retro and the usage report all call `parse`. Check each call site keeps the default.
- Unit test: a store text with a comparison record, a `comparison-run` follow-up whose record never came (interrupted), a headless child and a build grandchild under each, and a normal benchmark record. Only the benchmark record is left, and `model_diff`/`verdict_runs` over the result see no `--model` ID.

**Done when:** the unit tests pass and the AC-291.10 acceptance tests pass.

## t3 — Neutral-name word check

**Files:** scripts/cplat/compare_neutral.py, tests/cplat/test_compare_neutral_unit.py
**Covers:** AC-291.13
**Goal:** one pure function that finds the refused words in a name or text, as design.md "Neutral names" defines.

**Implementation notes:**
- `WORDS`, `STATEMENT_WORDS = ("bench", "benchmark")`, `FOUNDRY_ENV` as in the design.
- `hits(kind, text, task, statement=False) -> list[str]` returns the lines `not neutral: <kind> "<text>" of <task> contains "<word>"`, one per word found. The pattern is `(?<![A-Za-z])(word)s?(?![A-Za-z])`, ignoring case.
- `env_hits(env_added: dict, task) -> list[str]` checks each value, and the name of each variable outside `FOUNDRY_ENV`.
- Unit tests: `bench-todo-api`, `run_full2`, `Trials`, `EVAL` are hits; `explain`, `fulltext`, `plainly` are not; a statement may say "the full list" but not "benchmarks".

**Done when:** the unit tests pass.

## t4 — Candidate tasks, statements, hashes and prompts per setup

**Files:** scripts/cplat/compare_tasks.py, scripts/cplat/benchmark/compare/tasks.json, scripts/cplat/benchmark/compare/build/statement.md, tests/cplat/test_compare_tasks_unit.py
**Covers:** AC-291.3, AC-291.6
**Goal:** the candidates and everything derived from their files: hashes, the common text, each setup's prompts and the `full` spec.

**Implementation notes:**
- Write `tasks.json` as design.md "Data" gives it, with the `build` and `due-dates` entries. Sample `ika100-demo/todo-service`, `files_of` `136a96f10f74d692a34401627873c8a0b76bcea9`, and `tree` the tree id of that commit (`gh api repos/ika100/todo-api/git/commits/136a96f… --jq .tree.sha`). For `build`, `hidden_tests` and `reference` point at the files spec 286 added for the `build` workflow (read 286's entry in `benchmark/tasks.json`). Limits: 240 min, USD 15, USD 120.
- `build/statement.md`: what `spec-900.md` asks, in the statement format (`# title`, `## Problem`, `## Acceptance criteria` with one `- ` bullet per criterion, `## Out of scope`). It leaves out the benchmark sentence, criterion ids and foundry terms.
- `Task` dataclass and `load(name=None) -> list[Task]`: they refuse an unknown name, a missing file, a statement outside the format, and a statement with a foundry term, naming the word.
- `statement_sha(task)`, `hidden_tests_sha(task)` (sorted relative path plus content), `permissions_sha(rules)`.
- `PR_INSTRUCTION`, `common(task)`, `prompts(task, setup, number) -> list[tuple[str, str]]` (phase, prompt) per design.md "Prompts". Also `spec_text(task, number, slug, shape)`: front matter plus the statement, with `**AC-<NNN>.<i>** ` before each criterion bullet. `next_number(clone)`.
- Unit tests: the three setups' prompts contain the same statement and PR instruction word for word; only `full` has `/component:`. Removing the front matter and ids from `spec_text` gives the statement back. Every statement on disk passes `load`.

**Done when:** the unit tests pass and the AC-291.3 acceptance tests pass.

## t5 — Hidden-test grader and reference check for comparison tasks

**Files:** scripts/cplat/compare_grade.py, tests/cplat/test_compare_grade_unit.py
**Covers:** AC-291.1, AC-291.2, AC-291.5
**Goal:** grade a PR head and check a task's reference solution by the rules of AC-286.1 to AC-286.5, for any comparison task.

**Implementation notes:**
- `run(cmd, cwd, timeout)` is the seam for every git, gh and test call.
- `grade(task_paths, repo, pr_number, base_rev) -> dict`: a fresh clone into a temp folder outside every run folder, `git fetch origin pull/<n>/head`, checkout. The hidden tests go into `tests/_graded/`, `GRADE_BASE_DIR` is a worktree at `base_rev`, `test_command` runs with a 600 s limit, and the JUnit XML is parsed. It returns `{passed, total, failing, failures[{name, output ≤2000 chars}], commit, error}`. A checkout or start failure, or the time limit, sets `error`.
- `check_reference(task_paths, repo_or_dir, rev) -> (ok, line)`: the reference patch on a fresh checkout must pass every test, and the unmodified revision must fail at least one. It prints the design's line. It also accepts a local folder as the source, for development before the private copy exists.
- `exposed(transcript_paths, task_paths) -> bool`: a tool input that names the hidden tests' or the reference's folder.
- Unit tests use the `run` seam with JUnit fixtures: pass, failing tests, checkout error, timeout, reference both ways.

**Done when:** the unit tests pass.

## t6 — headless --setting-sources and first-line spec refs

**Files:** scripts/cplat/headless.py, scripts/cplat/budget.py, tests/cplat/test_headless_setting_sources_unit.py, tests/cplat/test_budget_spec_refs_unit.py
**Covers:** AC-291.3, AC-291.4
**Goal:** `full` runs through today's headless path with no user-level settings, and its plan prompt can carry the statement.

**Implementation notes:**
- `headless --setting-sources SOURCES`: it sets `os.environ["CPLAT_SETTING_SOURCES"]`, like `CPLAT_PLUGIN_DIRS`. `claude_cmd` adds `--setting-sources <value>` when the variable is set, so unit sessions built by `supervisor` get it too.
- With it set and plugin dirs given, `--settings.enabledPlugins` switches off every `<name>@<marketplace>` that the repo enables for a name loaded by `--plugin-dir`, so only the checkout's copy loads.
- `budget.spec_refs` and `budget.ships_in` read only the prompt's first line. Nothing else changes for a one-line prompt.
- Unit tests: the `--dry-run` command line holds `--setting-sources project` and the off-switches, and has neither without the option. A multi-line prompt `/component:plan 3\n\n… 422 … 2027-02-29` gives refs `["3"]` and ships 1.

**Done when:** the unit tests pass and the existing headless and budget tests still pass (`devbox run test-fast`).

## t7 — Loaded list, setup check, forbidden reads and end causes

**Files:** scripts/cplat/compare_loaded.py, tests/cplat/test_compare_loaded_unit.py
**Covers:** AC-291.4, AC-291.5
**Goal:** know from the sessions' own output and transcripts what a run had, and whether it is valid, as design.md "Loaded list and forbidden reads" defines.

**Implementation notes:**
- `read(stream_logs, transcript_paths) -> dict | None`, `breaks(setup, loaded, home, checkout, light_plugin) -> str | None`, `forbidden_reads(transcript_paths, repo, own_pr, own_branches) -> str | None`, `end_cause(stream_logs, ended) -> str | None` (`usage limit` through `usagelimit.detect`, `network` through `runs._OFFLINE_RE`).
- Read the `system`/`init` event of every session (plan and build steps of `full`, and its unit sessions from the headless logs). Return `None` when a session lacks one or when no instruction-file information is found.
- Model IDs come from the transcript calls (`transcripts`), main thread and per subagent.
- Unit tests with small inline stream and transcript fixtures for each setup, each break, each forbidden read (public repo, another PR number, `gh pr list --state closed`, another remote branch) and each end cause.

**Done when:** the unit tests pass.

## t8 — due-dates candidate (statement, hidden tests, reference solution)

**Files:** scripts/cplat/benchmark/compare/due-dates/statement.md, scripts/cplat/benchmark/compare/due-dates/hidden/conftest.py, scripts/cplat/benchmark/compare/due-dates/hidden/test_due_dates.py, scripts/cplat/benchmark/compare/due-dates/reference.patch
**Covers:** AC-291.1, AC-291.3
**Goal:** the harder candidate on the `todo-api` copy, with points 1 to 6 of the spec each checked by at least one hidden test.

**Implementation notes:**
- The statement asks for points 1 to 6 in plain words. It says the existing rule that refuses a `PATCH` body with neither `title` nor `done` is to change so that a body with only `due_on` is valid. It names no spec number, criterion id or foundry term.
- The hidden tests go through HTTP only (A2 of spec 286). Point 6 starts the version at `GRADE_BASE_DIR` (the start revision) on a fresh database, writes todos, then starts the version under test on the same database. Every todo must be unchanged and must accept a due date, with no manual step.
- `reference.patch` applies to the files of `136a96f`: a migration, the model, the router and validation, with the sample's own tests updated.
- Check with `compare_grade.check_reference` against a local checkout with the files of `136a96f`: the reference passes all tests, and the unmodified files fail at least one.

**Done when:** the reference check passes both ways, and `compare_tasks.load("due-dates")` accepts the statement.

## t9 — existing-change candidate on a private pypiserver copy, with adoption patch

**Files:** scripts/cplat/benchmark/compare/tasks.json, scripts/cplat/benchmark/compare/existing-change/statement.md, scripts/cplat/benchmark/compare/existing-change/hidden/conftest.py, scripts/cplat/benchmark/compare/existing-change/hidden/test_yanked.py, scripts/cplat/benchmark/compare/existing-change/reference.patch, scripts/cplat/benchmark/compare/existing-change/adoption.patch
**Covers:** AC-291.1, AC-291.3, AC-291.6
**Goal:** the candidate on a codebase the foundry did not generate (A2, A3), as design.md "Decisions" chooses it.

**Implementation notes:**
- Pin a release commit of `pypiserver/pypiserver`. Confirm the licence (zlib/libpng and MIT), a line count of 2,000 to 20,000 and its own `tests/`, and that upstream has no PEP 592 yank support at that commit or later. When it has, choose another change with the same properties.
- Add the `existing-change` entry to `tasks.json`: sample `ika100-demo/package-index`, `rev`, `adoption`, `test_command` for that codebase.
- The statement asks for yank support through `<file>.yanked` sidecar files. It refers to the existing rules (name normalisation, hash fragments, `--hash-algo`) without spelling them out.
- The hidden tests go through HTTP against the running server. `reference.patch` applies to the pinned commit.
- `adoption.patch`: the diff `cplat adopt --type service-python` makes on the pinned commit. It may touch no application code and no existing test. Check that with `git apply --stat` and say so in the task's commit.
- Check `compare_grade.check_reference` on the original and on the adopted revision (from a local clone of upstream at the pin).

**Done when:** both reference checks pass both ways, and `compare_tasks.load("existing-change")` accepts the entry.

## t10 — Session setup and launch per setup, limits, PR lookup and reset

**Files:** scripts/cplat/compare_session.py, tests/cplat/test_compare_session_unit.py
**Covers:** AC-291.1, AC-291.4, AC-291.6, AC-291.7
**Goal:** one run from a fresh clone to a reset sample, as design.md "Sessions" defines.

**Implementation notes:**
- `run(cmd, cwd)` is the seam. `start_rev(task, setup)`: the root commit of the `todo-api` copy, checked against `tree`. For `existing-change`, the pin; for `light`/`full`, the deterministic adoption commit (fixed identity, `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`).
- `plan_run(task, setup, run_id) -> RunPlan`: everything the command adds and a session can see (repo name and description, clone path, commits with message and author, env added, folders, prompts). `--dry-run` prints it and t3 checks it before anything starts.
- `prepare(plan)`: reset the remote `main` to the start revision (close open PRs, delete other branches, as in `runs_bench.reset_sample`), clone fresh, remove or rewrite the Claude Code files with `skip-worktree`, build the `light` plugin folder, and make `full`'s spec commit.
- `launch(plan, rid) -> SessionResult`. `plain`/`light`: `claude -p` (through `CPLAT_CLAUDE`) with the common flags, the stream saved to `<run folder>/session.jsonl`. Every 30 s it checks 240 min and USD 15 (`runs_usage.for_run(peek=True)`) and ends the session at either. `full`: `headless.main` in-process with `--setting-sources project`, the remaining minutes and cost, and the plugin dirs. The environment gets `CPLAT_RUN_PARENT`, `CPLAT_PLATFORM`, `CPLAT_USAGE_LIMIT_END=1`; `CPLAT_BENCHMARK` is removed.
- `new_pr(plan, keep) -> (number, head) | None`, `person_needed(result, pr) -> (yes|no, reason)`, `reset(plan, keep)`.
- Unit tests with a fake `claude` and the `run` seam: the files each setup has, flags and env per setup, the `PATH` without `cplat` in `plain`, the time limit ending a session, and `person_needed` for escalated, limit, no PR and a PR with failing tests.

**Done when:** the unit tests pass and the AC-291.4, AC-291.6 and AC-291.7 acceptance tests that need no store pass.

## t11 — Comparison records, open comparison, spent cost and qualification

**Files:** scripts/cplat/compare_records.py, tests/cplat/test_compare_records_unit.py
**Covers:** AC-291.2, AC-291.6, AC-291.11, AC-291.12
**Goal:** the state of a comparison from the private store and the local buffer, as design.md "Validity, currency and qualification" defines.

**Implementation notes:**
- `read() -> (records, followups)` through `runs_report.parse(..., comparisons=True)` over the store and `runs._read_buffer()`, keeping only `comparison` records and `comparison-*` follow-ups.
- `open_comparison(model, recs) -> str | None`, `new_id()`, `current(rec, task)`, `valid_cell(...)`, `valid_trials(...)`, `spent(comparison, recs) -> float` (with `usage_cost.exact` for unpriced usage), `qualification(task, comparison, recs, followups) -> (bool, reason)` with the reasons in the design's order, `qualified(...) -> list[str]`.
- `stale_active() -> list[str]`: local active `comparison` records whose process is gone, for the command to finish as `invalid: interrupted`.
- Unit tests: every qualification reason; outdated after a change of statement, hidden tests or sample revision; spent includes invalid, outdated and trial runs; the open comparison per model.

**Done when:** the unit tests pass.

## t12 — Comparison report and its JSON

**Files:** scripts/cplat/compare_report.py, tests/cplat/test_compare_report_unit.py
**Covers:** AC-291.8, AC-291.9
**Goal:** the figures, pair verdicts and final line exactly as design.md "Report" defines.

**Implementation notes:**
- `aggregate(comparison, recs, followups, tasks) -> dict` (the `--json` shape) and `render(agg) -> str`. Both are pure.
- Medians and spreads over valid comparison runs only. Trial runs appear only under `trials`. Clearly better means a gap ≥ 5 of 9. A metric differs when the medians differ by more than the larger spread. The verdict is the first line that applies, plus the too-easy line when all 27 passed. With an incomplete cell: `no decision: <n> of 27 valid runs`.
- Unit tests for each verdict line, the incomplete case, the too-easy line, a metric difference and its absence, and the header lines.

**Done when:** the unit tests pass and the AC-291.8 and AC-291.9 acceptance tests pass.

## t13 — cplat platform runs compare command

**Files:** scripts/cplat/runs_compare.py, scripts/cplat/runs.py, scripts/cplat/cplat.py, tests/cplat/test_runs_compare_unit.py
**Covers:** AC-291.1, AC-291.2, AC-291.7, AC-291.8, AC-291.11, AC-291.12, AC-291.13
**Goal:** the command of design.md "Command", tying the modules together.

**Implementation notes:**
- `runs.main`: `argv[:1] == ["compare"]` → `runs_compare.main(argv[1:])`. In `cplat.py`, add `compare` to the `platform runs` help line.
- Lock `<state dir>/compare.lock`. Refusals in the design's order (t1 price, plugins dirty, store, privacy through `gh repo view --json visibility,description`, root tree, reference check through t5, qualification through t11, neutrality through t3 over every `RunPlan` of t10).
- Finish stale active runs (t11) as `invalid: interrupted` first.
- One run: `runs.start("comparison", repo=…, mode="headless")`, register usage for the clone's transcript folder, write the `comparison-run` follow-up and flush, then `compare_session.prepare` and `launch`. Then the PR lookup and `compare_grade.grade` before the reset; `exposed`; `compare_loaded.read`, `breaks`, `forbidden_reads` and `end_cause`; the model check; `person_needed`. Then `runs.finish` with the design's record.
- Comparison loop over the order of rounds, skipping cells with enough valid current runs. Before each run, check the spending limit. After round 1, print the projected cost. Trial: three `plain` runs, then `<task>: <p> of 3 trial runs passed`.
- `--confirm` through `interactive()`, `--dry-run`, `--check-reference`, `--report [--json]` through t12.
- Unit tests over the CLI with every seam faked: each refusal line, the order and resume, spending stop and projection, trial and 4th-task refusal, confirm without a terminal.

**Done when:** the unit tests pass, every AC-291 acceptance test passes, and `devbox run test-fast` and `devbox run ci` are green.

## t14 — Docs and changelog fragment

**Files:** scripts/cplat/benchmark/README.md, docs/run-records.md, docs/FOUNDRY-VS-PLAIN.md, docs/changelog.d/291-setup-comparison.added.md
**Covers:** none
**Goal:** the maintainer can set up the private samples, run trials, confirm, run and read a comparison, and knows these records never reach a gate.

**Implementation notes:**
- `benchmark/README.md`: a `compare` section covering the three setups, candidates and replacement, the private samples and their neutral names, trial, confirm, comparison, resume, spending limit, report, and what a run's `invalid` means.
- `docs/run-records.md`: kind `comparison` and the exclusion (ADR-193).
- `docs/FOUNDRY-VS-PLAIN.md`: a pointer under "Plan" saying the measured comparison is `cplat platform runs compare`. Results are not published (non-goal).
- Changelog fragment in the house style, ending with `(#291).`

**Done when:** `devbox run ci` (link and fragment checks) passes.
