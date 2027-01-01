---
spec_id: 287-failed-benchmark-and-journey-runs-get-a
shape: platform
spec_hash: 57bcbe3a55cf
summary: Failed benchmark, journey and escalated headless runs get one read-only haiku transcript review, stored redacted in the run store and counted per cause in the weekly retro
tasks:
  - id: t1
    title: Select and queue reviewable runs when they finish
    files: [scripts/cplat/runs_review_select.py, scripts/cplat/runs.py, tests/cplat/test_runs_review_select_unit.py]
    covers: [AC-287.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The reviewer session on a copy of the run's transcripts
    files: [scripts/cplat/runs_review_session.py, tests/cplat/test_runs_review_session_unit.py]
    covers: [AC-287.2, AC-287.3, AC-287.4, AC-287.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Review orchestration, stored review follow-up and the runs review command
    files: [scripts/cplat/runs_review.py, scripts/cplat/runs.py, scripts/cplat/runs_store.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_review_unit.py]
    covers: [AC-287.1, AC-287.2, AC-287.3, AC-287.4, AC-287.5]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: Review right after headless, benchmark and journey runs end
    files: [scripts/cplat/headless.py, scripts/cplat/runs_bench.py, scripts/cplat/runs_bench_system.py, scripts/cplat/runs_bench_injection.py, scripts/cplat/runs_journey.py, tests/cplat/conftest.py]
    covers: [AC-287.2]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t5
    title: Failure causes section in the weekly retro
    files: [scripts/cplat/retro_causes.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py, tests/cplat/test_retro_causes_unit.py]
    covers: [AC-287.6, AC-287.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: Retro proposals may cite a recurring failure cause
    files: [scripts/cplat/retro_proposals.py, scripts/cplat/assets/retro-prompt.md, tests/cplat/test_retro_proposals_causes_unit.py]
    covers: [AC-287.8]
    parallel_safe: true
    depends_on: [t5]
    done: true
  - id: t7
    title: Document transcript reviews and add the changelog fragment
    files: [docs/run-records.md, docs/changelog.d/287-failed-runs-get-a-transcript-review.added.md]
    covers: [AC-287.2, AC-287.5, AC-287.6]
    parallel_safe: true
    depends_on: [t4, t6]
    done: true
---

# Plan: 287 Failed benchmark and journey runs get a transcript review

The contract (selection rules, local files, reviewer command, answer checks, stored follow-up, closing line, CLI, retro section, proposal rules) is in [design.md](design.md). ADR: [ADR-190](../../adr/190-failed-runs-get-a-transcript-review.md).

## t1: Select and queue reviewable runs when they finish

**Files:** scripts/cplat/runs_review_select.py, scripts/cplat/runs.py, tests/cplat/test_runs_review_select_unit.py
**Covers:** AC-287.1
**Goal:** a pure `select(rec, child_selected)` and `rule_text`, exactly as in design § Selection. Also the local queue and the weekly ledger (design § Local state), and `runs.finish` queuing each selected run.

**Implementation notes:**
- `CLASSES`, `WEEKLY_LIMIT = 20`, `select`, `rule_text`, `note(rec)`, `entries()`, `update(run_id, **fields)`, `session_started(run_id, at)` and `sessions_this_week(now) -> int` (distinct run ids in the ISO week of `now`). Every write happens under `runs._locked()`, and every function is never-raise, like `runs`.
- Journey rules: wall time is `journey.total.wall_minutes > 90`. Cost is `usage.totals.cost_usd > 14`, and only a number can breach. Platform defects are the extra rounds with `cause == "platform"` across `journey.stages`. A journey that is done and within all three limits is not selected.
- Benchmark rules: grade failed means `benchmark.grade` has a non-empty `failing` or a non-empty `error`. A `null` grade with `outcome == "done"` is not selected.
- `note(rec)`: `child_selected(id)` means `id` is in the queue. `chain` comes from walking `parent` through `runs.active()` (the parents are still active while a child finishes). `steps` come from `phases` plus the journey stages that ran. `facts` hold only fields already redacted by `runs._scrub`.
- `runs.finish`: after the record is buffered and the lock released, call `runs_review_select.note(rec)` inside `contextlib.suppress(Exception)`. The outcome, the warning and the flush stay unchanged.
- Unit tests: each rule and its boundary (90 / 90.1 min, USD 14 / 14.01, `"unknown"` cost, 0 / 1 platform round), the headless dedup, the chain, and the weekly count across an ISO week boundary.

**Done when:** the AC-287.1 selection tests pass, and the existing `test_runs*.py` tests still pass.

## t2: The reviewer session on a copy of the run's transcripts

**Files:** scripts/cplat/runs_review_session.py, tests/cplat/test_runs_review_session_unit.py
**Covers:** AC-287.2, AC-287.3, AC-287.4, AC-287.5
**Goal:** `review_session(entry, model, timeout_s=600)` returns `Accepted | Rejected | Failed | Unreviewable`, exactly as in design § Reviewer session.

**Implementation notes:**
- Find the transcripts with `transcripts.find(session, runs_usage.projects_root())`. Copy `<id>.jsonl` and `<id>/subagents/*` into a new `tempfile.mkdtemp(prefix="cplat-review-")`, and remove it in `finally`. With no sessions or no readable transcript, return `Unreviewable` and start no process.
- The prompt has these parts: the eight classes with the one-line definitions of the spec, the run's kind, outcome and `facts`, the steps with their UTC windows, the copied file names per session, and the reply schema as the last thing. It holds no path outside the copy folder.
- Build the command and environment as in the design: `--tools Read,Grep,Glob`, `--permission-mode dontAsk`, `--setting-sources project`, `headless.NO_MCP`, `--output-format json`. Drop `GH_TOKEN`, `GITHUB_TOKEN`, `CPLAT_*` and `CLAUDE_CODE_SESSION_ID`. `subprocess.run(..., timeout=timeout_s)` is the seam the tests replace through `$CPLAT_CLAUDE`.
- Classify failures as in the design: timeout, not installed, no credential (by output pattern), other.
- Check the answer in the design's order. Redact with `feedback.redact` before any check, so that rejection messages never echo a secret. Cut the finding to 300 characters after redaction.
- Unit tests: a fake claude that answers valid, wrong-class, foreign-session, bad-step and no-object replies, one with `GH_TOKEN=ghp_…` and `Authorization: Bearer …` in the finding, a timeout and a login error. Also check that the copy folder holds only transcripts and is gone afterwards.

**Done when:** the unit tests pass. The acceptance tests of AC-287.2 to AC-287.5 need t3 as well.

## t3: Review orchestration, stored review follow-up and the runs review command

**Files:** scripts/cplat/runs_review.py, scripts/cplat/runs.py, scripts/cplat/runs_store.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_review_unit.py
**Covers:** AC-287.1, AC-287.2, AC-287.3, AC-287.4, AC-287.5
**Goal:** `review_one(entry, model, again)`, `after(root_run_id)` and `main(argv)` for `cplat platform runs review`. Reviews are stored as `review` follow-ups next to the run record (design § Stored review, § Closing line, § CLI).

**Implementation notes:**
- `review_one` checks the weekly limit first (`sessions_this_week >= 20` means pending `weekly limit`, with the marker stored). Then it records the session start and calls `runs_review_session.review_session`. It maps each result to a state, stores the follow-up through `runs.followup(run_id, "review", data)` with `run_ended_at` set, and updates the queue entry.
- `after(root)`: return `None` when `CPLAT_REVIEW == "off"`. Otherwise take the pending entries with `run_id == root` or `root in chain`, oldest first, and return one `review: …` line. It never raises: an unexpected error becomes `pending (review error: <Type>)`.
- `main`: `review <run_id> [--again] [--model M]` and `review --pending [--model M]`, with the lookup order, refusals, lines and exit codes of the design. Check `--model` with `settings._check`. A record that is not in the queue but is selected by `select` is added to the queue first (`child_selected` then means "selected among the records found").
- `runs.main`: `argv[:1] == ["review"]` calls `runs_review.main(argv[1:])`. Add the form to the module docstring.
- `runs_store.record_path`: for a follow-up, the day is `record.get("run_ended_at") or record.get("at")`.
- `runs_report.aggregate`: add `"review"` to the follow-up kinds the per-run filing fold skips (line `follow = {...}`).
- Unit tests: the store is faked through `runs.open_store`, and `runs_review_session.review_session` is faked too. Cover a buffered review when the store is unset, public or unreachable. Cover `--again` overwriting the same path, the weekly limit at 20, `--pending` order, the refusal text, and that `after` prints nothing with `CPLAT_REVIEW=off`.

**Done when:** the acceptance tests of AC-287.1 (queueing and weekly limit) and AC-287.3 to AC-287.5 pass, and the existing `test_runs_store*.py`, `test_runs_report*.py` and `test_runs.py` tests pass.

## t4: Review right after headless, benchmark and journey runs end

**Files:** scripts/cplat/headless.py, scripts/cplat/runs_bench.py, scripts/cplat/runs_bench_system.py, scripts/cplat/runs_bench_injection.py, scripts/cplat/runs_journey.py, tests/cplat/conftest.py
**Covers:** AC-287.2
**Goal:** each of the three commands prints `runs_review.after(<its run id>)` as its last line when the line is not `None`. The outcome, exit code and earlier output do not change.

**Implementation notes:**
- `headless._main`: keep the run id in a separate variable that the `except` path does not reset. In the `finally` block, after `write_dispatch_result`, print `runs_review.after(rid)` unless `CPLAT_BENCHMARK` is set. The return value and the raised exception are unchanged.
- `runs_bench.main`: after each `run_once` (also per `--repeat` trial), print `after(result.run_id)`, before the repeat line. `runs_bench_system.main` and `runs_bench_injection.main` do the same after their run is written. A run whose command raised after `finish` stays pending.
- `runs_journey.end`: append the line to the returned lines.
- `tests/cplat/conftest.py`: add an autouse fixture that sets `CPLAT_REVIEW=off`, with the docstring "spec 287: no test starts a reviewer session; the tests of spec 287 remove it", next to `no_plugin_check`.

**Done when:** the AC-287.2 acceptance tests pass, and the full existing tests of `headless`, `runs_bench*` and `runs_journey` pass unchanged.

## t5: Failure causes section in the weekly retro

**Files:** scripts/cplat/retro_causes.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py, tests/cplat/test_retro_causes_unit.py
**Covers:** AC-287.6, AC-287.7
**Goal:** `report["failure_causes"]` and its private and public rendering, exactly as in design § Retro section. `retro post` refuses a public body that holds a review text.

**Implementation notes:**
- `retro_causes.section(records, followups, week)` uses `retro_report.week_bounds` and `previous_week`, `runs_review_select.select` and `CLASSES`. It keeps the newest `review` follow-up per run id. `render(sec, public)` and `private_texts(sec) -> list[(label, text)]` give the findings, evidence pointers and session ids.
- `retro.build_report` passes `followups` already. `retro_report.build` calls `retro_causes.section` and stores the result under `failure_causes`. `_render` adds the section after `## Escalations`, only when the key is present (an older `report.json` has none).
- `retro_report._index`: add `failure_causes.<class>` as the design says (current side only for classes other than `unknown` with at least 3 runs, previous side for all classes).
- `retro_report.leaks`: also return the label of each `private_texts` entry whose text occurs in the public body.
- Unit tests: counts for two weeks and the diff, `no data for this week`, unreviewable and not-reviewed counts (with a weekly-limit marker), and a public body that holds no finding, evidence or session id while the private body lists them. Also test that `leaks` catches a finding pasted into a proposal.

**Done when:** the AC-287.6 and AC-287.7 acceptance tests pass, and the existing `test_retro*.py` and `test_188_retro.py` tests pass.

## t6: Retro proposals may cite a recurring failure cause

**Files:** scripts/cplat/retro_proposals.py, scripts/cplat/assets/retro-prompt.md, tests/cplat/test_retro_proposals_causes_unit.py
**Covers:** AC-287.8
**Goal:** a spec proposal can cite `failure_causes.<class>` (at least 3 runs, not `unknown`). It is shown as `<class>: <n> runs`, counts toward the limit of 5, and is refused when it quotes a finding (design § Proposals).

**Implementation notes:**
- `_evidence_text`: render a `failure_causes.<class>` ref as `<class>: <n> runs`.
- `validate`: before the limit check, refuse a proposal whose title, problem or spec_line shares 30 or more consecutive characters with a finding in `report.get("failure_causes", {}).get("runs")`, after lowercasing and collapsing whitespace. Message: `quotes a review finding`.
- `retro-prompt.md`: one bullet saying that the `failure_causes.<class>` refs in the evidence index may support a spec proposal and count toward the limit. Extend the existing "no text copied" bullet with "review findings".
- Unit tests: 3 runs are accepted, 2 runs and `unknown` are refused (no evidence), a quoted finding is refused, and the limit of 5 includes failure-cause proposals.

**Done when:** the AC-287.8 acceptance tests pass, and the existing `test_retro_proposals.py` tests pass.

## t7: Document transcript reviews and add the changelog fragment

**Files:** docs/run-records.md, docs/changelog.d/287-failed-runs-get-a-transcript-review.added.md
**Covers:** AC-287.2, AC-287.5, AC-287.6
**Goal:** the user-facing description (spec `docs: needed`).

**Implementation notes:**
- `docs/run-records.md`: a section `### Transcript reviews` under `## Run records`. It says which runs are reviewed, the closing line, `cplat platform runs review <run_id> [--again] [--model M]` and `--pending`, the weekly limit of 20, `CPLAT_REVIEW=off`, where the review is stored and that it is redacted. In `### Weekly retro`, add one paragraph on `Failure causes` (the public issue shows counts and run ids only).
- Fragment: one paragraph in the style of the README, starting with `**Failed benchmark, journey and escalated unattended runs get a named failure cause (spec 287).**`, linking `../specs/287-failed-benchmark-and-journey-runs-get-a/spec.md` and `../adr/190-failed-runs-get-a-transcript-review.md`.

**Done when:** `devbox run ci` passes the link and fragment checks.
