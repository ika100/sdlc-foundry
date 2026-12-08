---
spec_id: 238-flaky-platform-tests-are-recorded-and
shape: platform
spec_hash: ebbae952860d
summary: Platform CI reruns 1-5 failed tests once, files flaky ones, quarantines tests with an open flaky issue, splits shards by recorded durations, and the retro counts it
tasks:
  - id: t1
    title: CI test core and the shard plugin's plan, quarantine, duration split and report fields
    files: [scripts/cplat/citests.py, tests/cplat/sharding.py]
    covers: [AC-238.1, AC-238.4, AC-238.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Shard coverage check includes the quarantined tests job
    files: [scripts/check-shards.py]
    covers: [AC-238.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Runs report pr-wait outcome share and p90
    files: [scripts/cplat/runs_report.py]
    covers: [AC-238.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Retro section Flaky tests from public ci artifacts and flaky issues
    files: [scripts/cplat/retro_flaky.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py]
    covers: [AC-238.7, AC-238.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: In-shard rerun of 1 to 5 failed tests with verdict lines
    files: [scripts/ci-rerun.py]
    covers: [AC-238.1, AC-238.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: Shard plan from open flaky issues and the last green main durations
    files: [scripts/ci-shard-plan.py]
    covers: [AC-238.4, AC-238.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: Flaky kind in autoissue, flaky filing with the GitHub cap, ci-flaky script
    files: [scripts/cplat/autoissue.py, scripts/cplat/flakyissue.py, scripts/ci-flaky.py]
    covers: [AC-238.2, AC-238.3, AC-238.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: Wire the ci workflow, docs and changelog
    files: [.github/workflows/ci.yml, CONTRIBUTING.md, docs/changelog.d/1265-flaky-tests-rerun-and-quarantined.added.md]
    covers: [AC-238.1, AC-238.2, AC-238.3, AC-238.4, AC-238.5, AC-238.6]
    parallel_safe: false
    depends_on: [t2, t5, t6, t7]
    done: true
---

# Plan — 238 Flaky platform tests are recorded and quarantined and shards balanced by duration

Levels: t1, t2, t3 (parallel) → t4, t5, t6, t7 (parallel) → t8. The contract is `design.md`, section Contract. Each task copies the parts it touches, and file formats and log lines are binding.

## t1 — CI test core and the shard plugin's plan, quarantine, duration split and report fields

**Files:** scripts/cplat/citests.py, tests/cplat/sharding.py
**Covers:** AC-238.1, AC-238.4, AC-238.6
**Goal:** with `--shard-plan`, a shard drops quarantined tests and splits the rest by duration (LPT, deterministic), and `--quarantined` runs only the quarantined tests. The report carries `split`, `estimate_s`, `notes`, `quarantined`, `quarantine_issues`, `failed` (40-line tails) and `durations`. Without `--shard-plan` the plugin behaves as today.

**Implementation notes:**
- `citests.py`: stdlib only (it is imported by the pytest plugin). Write `signature`, `title`, `tail`, `load_plan`, `Plan`, `split` and the constants exactly as in the contract.
- `split`: integer centiseconds; unknown ids take the median of all recorded values; ties go to the lower shard index; round-robin when durations are `None` or empty.
- `sharding.py`: add the options `--shard-plan PATH` and `--quarantined`. `--quarantined` needs `--shard-plan` and `--shard-report`; otherwise raise a `UsageError`.
- `collected` stays the full sorted collection. Quarantined items are matched by `citests.signature(nodeid)`.
- Record `failed[nodeid]` from the first failing report of each test, as `citests.tail(str(report.longrepr))`. Record `durations[nodeid]` as the sum of its phase durations, as `seconds` does today.
- Pass the estimate, split and notes from the workers via `workeroutput`, like `shard_collected`.

**Done when:** the acceptance tests for the plugin side of AC-238.4 and AC-238.6 pass, `citests.signature(x) == autoissue.raw_signature("flaky", x)` holds once t7 has merged, and `tests/cplat/test_fast_suite_112.py` passes for runs without `--shard-plan`.

## t2 — Shard coverage check includes the quarantined tests job

**Files:** scripts/check-shards.py
**Covers:** AC-238.5
**Goal:** a run passes only when every collected test ran in exactly one of the 4 shards or the quarantined job (shard 0), and the union of these is the collected suite.

**Implementation notes:**
- `load` accepts `shard` 0 and the new optional keys (type-checked like `wall_s`).
- Shard 0 is required when any report's `quarantined` is non-empty. Add the disagreement finding for `quarantined` and the OK line of the contract.
- `_timing` and `suite-time.json` ignore shard 0.
- Keep the module stdlib only (the cover job runs it with `python3`).

**Done when:** the acceptance tests of AC-238.5 pass. The spec-112 coverage tests are replaced by AC-238.5, so their remaining cases still pass.

## t3 — Runs report pr-wait outcome share and p90

**Files:** scripts/cplat/runs_report.py
**Covers:** AC-238.8
**Goal:** `cplat platform runs report --since 14 --repo <slug>` (text and JSON) states the share of pr waits that ended neither green nor merged and the p90 of green or merged waits. These are the two figures AC-238.8 compares with the baseline.

**Implementation notes:**
- `aggregate_pr_wait_outcome(kept)` as in the contract, under the JSON key `pr_wait_outcome`, with the text line after `pr-wait results:`.
- Leave `aggregate_pr_wait` unchanged (the retro reads it).

**Done when:** the acceptance tests for the report side of AC-238.8 pass, and the existing runs-report tests pass.

## t4 — Retro section Flaky tests from public ci artifacts and flaky issues

**Files:** scripts/cplat/retro_flaky.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py
**Covers:** AC-238.7, AC-238.8
**Goal:** the weekly retro has a `## Flaky tests` section with these figures for the covered week and the week before, each with the previous value: rerun count, flaky count, failed count, flaky share, quarantined at week end, and the top 5 flaky tests with counts and issue numbers. A week with no ci runs shows `no data for this week`.

**Implementation notes:**
- `retro_flaky.py`: `fetch`, `section`, `unavailable`, `render` and `FlakyError` as in the contract. Use `retro_github.gh` only, as `retro_suite` does. Use `citests.signature` to map ids to issues.
- `retro.build_report`: call `fetch(repo, first)`, where `first` is the previous week's Monday. Any exception yields `unavailable(reason)`, so the retro never fails over this section. Pass the result as `flaky=`.
- `retro_report.build(..., flaky=None)` stores it under `flaky` when it is not `None`. `_render` appends `retro_flaky.render` after the suite-time block, with a local import as `retro_suite` uses.

**Done when:** the acceptance tests of AC-238.7 and the retro side of AC-238.8 pass, and the existing retro tests pass.

## t5 — In-shard rerun of 1 to 5 failed tests with verdict lines

**Files:** scripts/ci-rerun.py
**Covers:** AC-238.1, AC-238.6
**Goal:** after a shard's pytest run, the script reruns 1–5 failed tests once each at the same commit. A test that passes on the rerun does not fail the shard. The log ends with `<flaky|failed> <test id>` lines. With more than 5 failures there is no rerun. The header names the shard's estimated total time or the round-robin note.

**Implementation notes:**
- The CLI, steps 1–5 and exit codes are exactly as in the contract. Add `scripts/cplat` to `sys.path` and import `citests` (`RERUN_LIMIT`).
- Run each rerun as `subprocess.run([*argv, "-n", "0", "-p", "no:cacheprovider", test_id], cwd=<repo root>)` and stream its output. The verdict lines come after all rerun output.
- Write `rerun` back into the report atomically (write a temporary file, then rename) before printing the verdict lines.

**Done when:** the acceptance tests of AC-238.1 pass (driving the script with a stub pytest command), and the acceptance tests for the header line of AC-238.6 pass.

## t6 — Shard plan from open flaky issues and the last green main durations

**Files:** scripts/ci-shard-plan.py
**Covers:** AC-238.4, AC-238.6
**Goal:** `scripts/ci-shard-plan.py --repo R --out PATH` writes `shard-plan.json`: the quarantine from open `flaky` issues, and the durations from the newest `cplat-test-durations` of a successful `ci` push run on main. Each source that cannot be read becomes `null`, with its note printed. The script always exits 0.

**Implementation notes:**
- Read issues through `autoissue.GhTracker().open_issues(R, ["flaky"])`. Read workflow runs, artifacts and the download through `autoissue.gh` (tests replace it), with the endpoints of the contract.
- The lowest issue number wins for a duplicated signature. Ignore issues without a `Signature: flaky:` line.
- Use a temporary directory for the download and parse it as JSON. Reject the durations unless they are `{str: number}`.

**Done when:** the acceptance tests for the plan side of AC-238.4 (including `quarantine list unavailable: all tests blocking`) and AC-238.6 (including `no recorded durations: round-robin split`) pass.

## t7 — Flaky kind in autoissue, flaky filing with the GitHub cap, ci-flaky script

**Files:** scripts/cplat/autoissue.py, scripts/cplat/flakyissue.py, scripts/ci-flaky.py
**Covers:** AC-238.2, AC-238.3, AC-238.4
**Goal:** each test reported `flaky` is filed as `[auto] flaky test: <id>` with its signature, labels and body, or gets one occurrence comment on the oldest open issue. Spec 088's dedup, reopening and wontfix rules apply, plus a 24 h cap counted on GitHub. A filing that fails prints `<id>: not filed: <reason>` and never changes the job result. `record` writes the durations and reruns files. `quarantine-log` prints the quarantined tests with their issues and results.

**Implementation notes:**
- `autoissue`: add the `flaky` kind, labels, `SIGNATURE_LINE`, `Draft.title`, `Draft.comment_lines` and `file_once` as in the contract. `_title`, `render_comment` and the ledger path stay as they are for the other kinds. Existing payloads without the new fields must still load (`from_payload`).
- `flakyissue.py`: `draft`, `github_cap_count` (through `autoissue.gh`), and `file_flaky`, which maps `Outcome` and its reason to the line of the contract.
- `ci-flaky.py`: the subcommands `file`, `record` and `quarantine-log`. Read the environment variables named in the contract. With `FORK=true` make no GitHub call. Exit 0 always.
- `retro_report.py` and `triage_facts.py` keep their own signature patterns. Do not widen them here.

**Done when:** the acceptance tests of AC-238.2, AC-238.3 and the `quarantine-log` part of AC-238.4 pass, and the spec 088/091/092 autoissue tests pass.

## t8 — Wire the ci workflow, docs and changelog

**Files:** .github/workflows/ci.yml, CONTRIBUTING.md, docs/changelog.d/1265-flaky-tests-rerun-and-quarantined.added.md
**Covers:** AC-238.1, AC-238.2, AC-238.3, AC-238.4, AC-238.5, AC-238.6
**Goal:** the `ci` workflow runs the plan, shards with rerun, the always-green quarantined job and the cover job with filing and records, exactly as in the contract's Workflow section. `ci-success` still needs only today's jobs.

**Implementation notes:**
- Add the `shard-plan` job (permissions `contents: read, issues: read, actions: read`) and change `platform-tests` (`needs`, `if: ${{ !cancelled() && … }}`, plan download, the combined pytest + rerun step).
- Add the `quarantined-tests` job (name `quarantined tests`, `continue-on-error: true` on every step, not in `ci-success`).
- Change `platform-tests-cover`: `needs` gains `quarantined-tests`; permissions `contents: read, issues: write`; add the filing step (`continue-on-error: true`, `FORK`, `RUN_URL`, `GH_TOKEN`), the record step, and the `cplat-test-durations` (main, 14 days) and `cplat-ci-reruns` (35 days, `if-no-files-found: ignore`) uploads.
- Artifact names: `cplat-test-plan`, `cplat-shard-q`. Neither may match another job's download pattern by mistake, and `cplat-shard-*` must match `cplat-shard-q`.
- Pin actions by the SHAs already in the file. `pin-actions.py --check` and actionlint must pass.
- CONTRIBUTING.md, the sentence on shards: rerun, quarantine via open `flaky` issues, duration split.
- Changelog fragment per `docs/changelog.d/README.md`, naming #1265.

**Done when:** `python3 scripts/pin-actions.py --check` passes, actionlint on `.github/workflows/ci.yml` passes, the workflow-structure acceptance tests of the covered criteria pass, and `tests/cplat/test_fast_suite_112.py`, `tests/cplat/test_185_suite_time.py` and `tests/cplat/test_test_tools_127.py` pass.
