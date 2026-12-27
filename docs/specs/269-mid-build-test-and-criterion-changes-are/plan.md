---
spec_id: 269-mid-build-test-and-criterion-changes-are
shape: platform
spec_hash: d08bfd9ac938
summary: A frozen test an independent review finds wrong, and a criterion change that follows another spec, are recorded as corrections while the build goes on; a change to the spec's own criteria stops at once; renamed paths pass alone; the land waits for one approval of every correction, answered item by item; the report and retro count them
tasks:
  - id: t1
    title: Corrections ledger, follows validation, run-record items and follow-ups
    files: [scripts/cplat/corrections.py, scripts/cplat/runs.py, tests/cplat/test_corrections_ledger.py]
    covers: [AC-269.3, AC-269.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Path renames recorded on main pass a frozen test
    files: [scripts/cplat/testdiff_rename.py, tests/cplat/test_testdiff_rename.py]
    covers: [AC-269.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Runs report and weekly retro count spec corrections
    files: [scripts/cplat/runs_report.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py, tests/cplat/test_corrections_report.py]
    covers: [AC-269.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Approve and reject a correction, reopen its task, build state shows rebuilds
    files: [scripts/cplat/corrections_settle.py, scripts/cplat/buildcmd.py, tests/cplat/test_corrections_settle.py]
    covers: [AC-269.8, AC-269.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: End-of-task criteria check and the gate's recorded-item filter
    files: [scripts/cplat/corrections_gate.py, scripts/cplat/spec_approved.py, tests/cplat/test_corrections_gate.py]
    covers: [AC-269.3, AC-269.4, AC-269.6, AC-269.11]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: PR blocks, PR gate hint and the land's wait for the person
    files: [scripts/cplat/corrections_pr.py, scripts/cplat/ship.py, scripts/cplat/pr_open.py, tests/cplat/test_corrections_pr_land.py]
    covers: [AC-269.5, AC-269.6, AC-269.7, AC-269.11]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: test-diff --correct, review verdicts, cplat spec corrections and the task-done hook
    files: [scripts/cplat/testdiff_correct.py, scripts/cplat/spec_corrections.py, scripts/cplat/spec.py, tests/cplat/test_testdiff_correct.py]
    covers: [AC-269.1, AC-269.2, AC-269.3, AC-269.4, AC-269.5, AC-269.6, AC-269.8, AC-269.9, AC-269.11]
    parallel_safe: true
    depends_on: [t1, t2, t4, t5]
    done: true
  - id: t8
    title: dispatch answer settles keyed correction questions; system ship never resumes them
    files: [scripts/cplat/dispatch.py, scripts/cplat/dispatch_answer.py, scripts/cplat/appship_sched.py, tests/cplat/test_dispatch_answer_corrections.py]
    covers: [AC-269.7, AC-269.8, AC-269.9]
    parallel_safe: true
    depends_on: [t4, t6]
    done: true
  - id: t9
    title: Build and ship prompts, register, spec 239 note, docs, version and changelog
    files: [plugins/component/references/build-test-approval.md, plugins/component/commands/build.md, plugins/component/references/build-pr.md, plugins/component/commands/ship.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/references/build-pr.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/register.yml, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/269-spec-corrections.added.md]
    covers: [AC-269.1, AC-269.3, AC-269.4, AC-269.7, AC-269.9, AC-269.11]
    parallel_safe: false
    depends_on: [t7, t8]
    done: true
---

# Plan — 269 Mid-build test and criterion changes are approved once

Levels: t1, t2, t3 (parallel) → t4, t5, t6 (parallel; disjoint files) → t7, t8 (parallel; disjoint files) → t9. The contract is `design.md`, section Contract; each task copies the parts it touches. t3 depends on nothing: it reads the run-record keys and the follow-up line the contract fixes. `spec.py`, `ship.py` and `dispatch_answer.py` each belong to one task, so the logic lives in new modules those files only route to.

## t1 — Corrections ledger, follows validation, run-record items and follow-ups

**Files:** scripts/cplat/corrections.py, scripts/cplat/runs.py, tests/cplat/test_corrections_ledger.py
**Covers:** AC-269.3, AC-269.6
**Goal:** the data layer every other task uses: the ledger `<runs state dir>/spec-corrections.json` with entries exactly as design.md's "Ledger entry and run-record item", ids `C<n>`, the run record's `spec_corrections` items, `--follows` validation, the recorded-criteria view and the sync from committed Changelog lines.

**Implementation notes:**
- `corrections.py` (new): `person_present()`, `built_spec(root) -> Spec` (ship state's spec, else the one building spec of `spec.judged_specs`; else PlatformError `no single spec is being built here`), `validate_follows(root, text) -> str | None` (the exit-1 message or None; PR `#<n>`/URL via `gh pr view --json state`, spec via `git show origin/main:docs/specs/<id>/spec.md`, falling back to `main`; `gh` through `core.run(..., check=False)` so tests replace it).
- Ledger: `entries(repo, spec)`, `entry(repo, spec, cid)`, `pending(root, spec)`, `update(repo, spec, cid, **fields)`, atomic write under `.corrections.lock`, the same pattern and helpers as `testdiff_defer` (`_lock`, `_read`, `_write`; reuse `testdiff_defer.repo_slug`, `store_blob`, `_now`; copy none).
- `record_test(root, red, file, old, new_bytes, kind, reason, follows, finding, task) -> dict` writes the approvals record (`kind: "corrected"`, `correction_kind`, `correction`, `blob`), the ledger entry (upsert of a pending entry of the same file keeps its id; `old`/`new` = assertion lines removed/added by `Counter(spec._assert_lines(...))`), and the run-record item via `runs.mutate(runs.current_run(root), …)` (upsert by `id`; a missing run is no error).
- `record_criterion(root, built, changed_spec, follows, reason, task) -> dict` from `red_scope.criteria` of `red_scope.base_commit` and HEAD (ids added, changed, removed; `old_lines` = the whole approved bullet lines from the base text).
- `recorded_criteria(root) -> {spec id: {ac: text|None}}` (status pending or approved) and `sync(root, spec_id)` (marks pending entries from the built spec's HEAD Changelog lines `correction C<n> approved by the user: …` / `… rejected by the user: <reason>`).
- `runs.py`: `correction_followup(run_id, cid, status, reason)` per the contract (`followup: "spec-correction"`, signature `correction:<id>`), reusing `_buffer_followups`; no run id → None.

**Done when:** `tests/cplat/test_corrections_ledger.py` covers ids, upsert, follows validation (approved spec, draft spec, merged and open PR with a stubbed `gh`), `recorded_criteria` and `sync`, and passes with the existing runs tests (`cplat quiet test-fast -- tests/cplat/test_corrections_ledger.py tests/cplat/test_239_deferred_cmd.py`).

## t2 — Path renames recorded on main pass a frozen test

**Files:** scripts/cplat/testdiff_rename.py, tests/cplat/test_testdiff_rename.py
**Covers:** AC-269.5
**Goal:** `testdiff_rename.judge(root, red, old, new) -> str | None` exactly as design.md's "Paths renamed on main": candidate pairs from `main`'s recorded renames since the merge base of the red commit and `main` (files and the directory pairs they imply), counted only when the old path is absent on `main` and the new one exists, and accepted only when substituting them turns `old` into `new` exactly.

**Implementation notes:**
- `M` = `origin/main` when `git rev-parse --verify -q origin/main` succeeds, else `main`; no `main` or no merge base → None.
- One `git log -M --diff-filter=R --name-status --format=` call; directory pairs from the common path suffix (`a/x/f.py → b/x/f.py` gives `a/x → b/x`, `a → b`), deduplicated; existence via `git cat-file -e` and `git ls-tree`.
- Whole-path replacement, longest old path first (a path not preceded by `[\w./-]`, followed by end, `/` or a non-path character); the text is `path renamed on main: <old> -> <new>`, several used pairs joined by `, ` in order of first occurrence.
- Never raises: any git failure → None.

**Done when:** `tests/cplat/test_testdiff_rename.py` (temporary git repos: a file rename, a folder rename, a rename not on main, an old path still present, an extra non-path change) passes.

## t3 — Runs report and weekly retro count spec corrections

**Files:** scripts/cplat/runs_report.py, scripts/cplat/retro.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py, tests/cplat/test_corrections_report.py
**Covers:** AC-269.10
**Goal:** `cplat platform runs report` prints `spec corrections: <n> (design <a>, existing <b>, main moved <c>; approved <x>, rejected <y>, pending <z>; paths renamed on main <r>)` and `--json` has `spec_corrections` with the counts of design.md's "Report and retro"; the weekly retro report carries the same counts for its week and renders the same line.

**Implementation notes:**
- `runs_report.aggregate_corrections(kept, followups) -> dict` and `corrections_line(d) -> str`; status from the newest `spec-correction` follow-up for `(run_id, "correction:<id>")`, else the item's; renames = deduplicated `(file, old, new)` of `paths_renamed_on_main` per record.
- Append the key right after `deferred_test_approvals` (before the conditional `validation`), so `test_239_report.py`'s order checks hold; the text line after the deferred lines.
- Update the key-order assertions in `test_runs_report.py` and `test_runs_report_unclassified.py` (`list(agg)[-8:-6]` shifts by one) with an `AC-269.10 appends spec_corrections` comment.
- `retro_report.build(..., followups=None)` adds `rep["spec_corrections"] = runs_report.aggregate_corrections(cur, followups or [])`; `_render` prints `corrections_line` in both the public and the private body (counts only, no names); `retro.build_report` passes the parsed follow-ups.

**Done when:** `tests/cplat/test_corrections_report.py` passes and the existing report and retro tests pass (`cplat quiet test-fast -- tests/cplat/test_runs_report.py tests/cplat/test_runs_report_unclassified.py tests/cplat/test_239_report.py tests/cplat/test_retro_report.py tests/cplat/test_retro_cli.py`).

## t4 — Approve and reject a correction, reopen its task, build state shows rebuilds

**Files:** scripts/cplat/corrections_settle.py, scripts/cplat/buildcmd.py, tests/cplat/test_corrections_settle.py
**Covers:** AC-269.8, AC-269.9
**Goal:** `corrections_settle.approve(root, spec_id, cid, item=None)` and `reject(root, spec_id, cid, reason, item=None)` behave exactly as design.md's "approve … and reject": the person-present refusal, the checkout choice, the approvals file, the committed Changelog lines (the changed spec's `approved: <ids> follow <X> (spec <B>)` line for a criterion), the reject commit that puts the content back and reopens the task, the push, the ship state's `phase: build` and `corrections_rebuild`, ledger status and follow-up, and the output lines.

**Implementation notes:**
- Commits with `git commit -s` in the chosen checkout; Changelog lines through `spec.add_changelog`; the task reopen edits only the task's `done: true` in `plan.md` front matter (the inverse of `spec._set_done_in_text`, done locally here).
- Test reject: content from `before_blob` (`git cat-file blob`), else `testdiff_defer.last_accepted(root, red, file)`; written with `testdiff_defer.write_back`; approvals record restored from `previous_approval` (as `spec_deferred._put_back`).
- Criterion reject: each id's bullet replaced by its `old_lines` text; a removed id's bullet re-inserted after its predecessor id; an added id's bullet removed.
- Ship state via `ship.load_state`/`save_state`; an escalated run is revived first (`ship.revive_escalated`), as `dispatch_answer._send_back_to_build` does.
- `buildcmd.state`: `rebuilds` in `--json` and `rebuild:` text lines from `corrections_rebuild` (design.md "`cplat component build state`").
- Raises `PlatformError` for every refusal (callers print `ERROR:` and exit 1).

**Done when:** `tests/cplat/test_corrections_settle.py` (temporary repo with a ship state: approve test and criterion, reject test and criterion, unattended refusal, no pending id) passes with `tests/cplat/test_ship_land_back_to_build.py`.

## t5 — End-of-task criteria check and the gate's recorded-item filter

**Files:** scripts/cplat/corrections_gate.py, scripts/cplat/spec_approved.py, tests/cplat/test_corrections_gate.py
**Covers:** AC-269.3, AC-269.4, AC-269.6, AC-269.11
**Goal:** `corrections_gate.end_of_task(root, spec, task) -> (code, lines)` returns exactly design.md's "End of a task" outcomes (exit 4 with the escalation for the built spec's own criteria, exit 1 with today's line and the `fix:` line for an unrecorded change of another spec, the pending line per recorded spec and 0 otherwise); `spec_approved.criteria_changes` skips a spec whose change equals a recorded item, so the freeze gate, the red check and `ship pr` pass recorded items and still refuse everything else.

**Implementation notes:**
- `spec_approved.criteria_changes(root, base, specs=None, recorded=None)`: `recorded` defaults to `corrections.recorded_criteria(root)` (a failure reading it means nothing recorded); compare the added, changed and removed ids and their current texts with the recorded `new`. The line text stays byte for byte (tests of #1512 read it).
- The gate splits `criteria_changes` by spec id (the line starts with the spec's `spec.md` path); the own-spec question uses `red_scope.criteria` old/new texts and `git log -1 --format=%B <base>..HEAD -- <spec.md>`.
- In a ship (`ship.load_state(root)` not None) it calls `ship.escalate(root, reason, "decision", questions=[question])`; outside it only returns the `ESCALATE:`/`QUESTION:` lines.
- The removal of a criterion a `(replaces …)` marker named and the `approved` Changelog bullet keep passing as today (AC-269.11).

**Done when:** `tests/cplat/test_corrections_gate.py` passes with the #1512 and freeze tests (`cplat quiet test-fast -- tests/cplat/test_corrections_gate.py tests/cplat/test_1512_red_check_scope.py`).

## t6 — PR blocks, PR gate hint and the land's wait for the person

**Files:** scripts/cplat/corrections_pr.py, scripts/cplat/ship.py, scripts/cplat/pr_open.py, tests/cplat/test_corrections_pr_land.py
**Covers:** AC-269.5, AC-269.6, AC-269.7, AC-269.11
**Goal:** the PR a run opens carries design.md's marked block (`Spec changes awaiting approval`, `Paths renamed on main`); `ship pr` keeps refusing an unrecorded criterion change with the new hint; `ship land` with green checks and a pending item merges nothing, whatever `gates.approve_specs` says, prints the `waiting for the person:` line and the items, escalates cause `decision` with one keyed question per item when unattended (exit 5) or lists the answer commands when attended (exit 5); with none pending it merges as today.

**Implementation notes:**
- `corrections_pr.py` (new): `START`/`END` markers, `section(repo, spec_id)` from the ledger and the current run record's `paths_renamed_on_main`, values through `feedback.redact`; `apply(body, block)` after `deferred_pr.END`, else `runs_built.END`, else appended.
- `ship.open_pr`: `_corrections_block` after `_deferred_block` (a failure is a `note:` line); the hint text of the #1512 refusal per design.md; the first line unchanged.
- `ship.escalate(..., keys: list[str] | None = None)` adds `key` to each `st["questions"]` item; nothing else changes.
- `ship._land`: right after the `GREEN:` line, `corrections.sync` and `corrections.pending`; pending → raise `AwaitingPerson(lines)` (unattended: `escalate` with keys first and `st["corrections"]` saved); `main` prints the lines and returns 5. AC-239.8's merged line stays in `_merged`.
- `pr_open._how_built`: apply the same block after the deferred block, never failing the PR.

**Done when:** `tests/cplat/test_corrections_pr_land.py` (stubbed `gh` and checks: pending unattended, pending attended, none pending, each `gates.approve_specs` value, the PR block) passes with `cplat quiet test-fast -- tests/cplat/test_239_pr_land.py tests/cplat/test_pr_open.py tests/cplat/test_ship_land_back_to_build.py`.

## t7 — test-diff --correct, review verdicts, cplat spec corrections and the task-done hook

**Files:** scripts/cplat/testdiff_correct.py, scripts/cplat/spec_corrections.py, scripts/cplat/spec.py, tests/cplat/test_testdiff_correct.py
**Covers:** AC-269.1, AC-269.2, AC-269.3, AC-269.4, AC-269.5, AC-269.6, AC-269.8, AC-269.9, AC-269.11
**Goal:** the commands of design.md behave exactly as written: `cplat spec corrections review`, `cplat spec test-diff --correct` (its check order, the AC-239.3 refusal reasons, the rejected-file refusal with its escalate line, the recorded line), `cplat spec corrections` list/`--json`/`add`/`approve`/`reject`, `cplat spec task-done` running the end-of-task gate, and plain `test-diff` reporting `pending correction (<kind>): <reason>`, `approved by the user: correction C<n>` and `path renamed on main: <old> -> <new>` (recorded in `paths_renamed_on_main`).

**Implementation notes:**
- `testdiff_correct.py` (new): the review store `<git dir>/cplat-test-reviews.json` (`record_review`, `review_for(root, red, file)`, run-record `test_reviews`), `correct(root, red, file, task, kind, reason, follows) -> (code, lines)`; judgement through `testdiff_defer.judge(old, new, file, answer="correction")` and `last_accepted`; recording through `corrections.record_test`.
- `spec_corrections.py` (new): `add_parser(sub)` (`words` = `[add|review|approve|reject] spec [file|C<n>]`, `--follows`, `--reason`, `--task`, `--verdict`, `--kind`, `--finding`, `--by`, `--json`) and `main(ns, root) -> int`, the `spec_deferred` pattern; approve/reject call `corrections_settle`; add calls `corrections.record_criterion` after its checks.
- `spec.py`: `test-diff` gets `--correct FILE`, `--kind {design,existing,main-moved}`, `--follows`; the route sits next to `--defer`, after base resolution. `test_diff`: `kind: "corrected"` → `pending correction (<correction_kind>): <reason>`; committed correction approvals of judged specs; `testdiff_rename.judge` last for files still refused. The plain route appends renames to the run record (never changing the result). `task-done` calls `corrections_gate.end_of_task` before `task_done` and returns its code. Register and route the `corrections` subparser. Keep `test_diff`'s structure otherwise.
- `--approve` stays refused in an unattended session with today's text; `--defer` unchanged (AC-269.11).

**Done when:** `tests/cplat/test_testdiff_correct.py` passes with the existing test-diff tests (`cplat quiet test-fast -- tests/cplat/test_239_defer.py tests/cplat/test_239_deferred_cmd.py tests/cplat/test_211_test_diff.py tests/cplat/test_spec_324.py tests/cplat/test_headless_cannot_approve_983.py`) and the acceptance tests of AC-269.1 to AC-269.6, AC-269.8, AC-269.9 and AC-269.11 that need no prompt pass.

## t8 — dispatch answer settles keyed correction questions; system ship never resumes them

**Files:** scripts/cplat/dispatch.py, scripts/cplat/dispatch_answer.py, scripts/cplat/appship_sched.py, tests/cplat/test_dispatch_answer_corrections.py
**Covers:** AC-269.7, AC-269.8, AC-269.9
**Goal:** `cplat dispatch answer <item> --question C<n>|K --answer TEXT` on a stop whose question carries a `key` approves or rejects that correction through `corrections_settle` (local worktree, or the remote clone then pushed), with the refusals, output lines and resume of design.md's "`cplat dispatch answer`"; a system ship coordinator never resumes such a stop with a suggested answer.

**Implementation notes:**
- `dispatch.py`: `--question` becomes a string matching `^\d+$|^C\d+$` (else `ItemRefused`); `_answer` passes it on.
- `dispatch_answer.py`: `_keyed(state, question)` finds the keyed question; `_answer_corrections(...)` parses `approve` / `reject: <reason>`, refuses with `PlatformError` (exit 1), calls `corrections_settle` with `item=` from `state["corrections"]` when the ledger lacks the entry, records `answers[C<n>]`, resumes once every keyed question has an answer; after a rejection the stopped ship state goes to `build` (as `_send_back_to_build`). Unkeyed stops keep today's path, integer `K` included.
- `appship_sched.PERSON_ONLY` also matches `waiting for the person:`, so `settle` returns `ask`/`hold`, never `resume`, for this stop (A7, the #1513 loop).

**Done when:** `tests/cplat/test_dispatch_answer_corrections.py` passes with `cplat quiet test-fast -- tests/cplat/test_dispatch_answer_keeps_approval.py tests/cplat/test_dispatch_answer_land.py tests/cplat/test_dispatch_answer_remote.py tests/cplat/test_1513_person_only_stops.py`.

## t9 — Build and ship prompts, register, spec 239 note, docs, version and changelog

**Files:** plugins/component/references/build-test-approval.md, plugins/component/commands/build.md, plugins/component/references/build-pr.md, plugins/component/commands/ship.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/references/build-pr.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/register.yml, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/269-spec-corrections.added.md
**Covers:** AC-269.1, AC-269.3, AC-269.4, AC-269.7, AC-269.9, AC-269.11
**Goal:** a build that fails a frozen test asks the independent reviewer, records its verdict, has the tester correct a `wrong` test and records the correction, and goes on; task-done's exit 1 and 4 are followed; a reopened task's coder gets the person's reason; an attended build asks the pending items once before its PR; `/component:ship` handles the land's exit 5. Ships as component 1.38.0 with a changelog fragment.

**Implementation notes:**
- `build-test-approval.md`: reword the hard rule to "Only the user approves a test change, with `--approve` or by answering a correction; never decide yourself that a change is fine, because a changed test is a changed spec." Add "A frozen test a task cannot pass": the reviewer (`agents.reviewer`, `model: "sonnet"`, neither the coder nor the tester) gets the criterion, `design.md`'s contract, the test and the failure, and replies `VERDICT: wrong <design|existing|main-moved> — <finding naming the criterion id>` or `VERDICT: right — <why>`; `cplat spec corrections review <id> <file> --verdict … --kind … --finding '…' --by reviewer --task <task>`; `wrong` → the tester ("**Acceptance mode.** Correct only `<file>` as this finding says; keep every test, criterion id and assertion: <finding>"), then `cplat spec test-diff --correct <file> --task <task> --kind <kind> --reason '<finding>'` (exit 0 → on; exit 1 → its `escalate:` line, cause `decision`); `right` → the coder again as today. task-done exit 1 → `cplat spec corrections add <NNN> --follows <spec|PR> --reason '<why>' --task <task>`, then task-done again; exit 4 → stop (escalated, or `runs end --outcome escalated` with its lines). A `rebuilds[]` task's coder prompt adds "The person rejected the correction of `<file>`: <reason>. Build to the test as it is now." Every sentence carries its reason clause. Keep the words `--approve` and `approved_test_diffs` (pinned by `test_lean_prompts.py`).
- `build.md`: 2.4 task-done and 2.5 "then escalate" point to `build-test-approval.md` for a frozen test a coder names wrong and for task-done exit 1/4; 2.3 `rebuilds[]` (from `cplat component build state <id> --json`) points there too, Phases 3–4 run again after a rebuild.
- `build-pr.md`: after `cplat pr open`, `cplat spec corrections <id>`; pending items → ask the person every item in one message (A10), record each answer with `cplat spec corrections approve|reject`; a rejection goes back to Phase 2 for its task.
- `ship.md` Phase `land`: `waiting for the person:` (exit 5) → attended: ask the listed items in one go, record each with `cplat spec corrections approve|reject`, run land again; unattended: stop, `cplat` escalated already.
- Register (spec 168): `build-test-approval.yml` R1 text and new entries (next free `R<n>`, `practice`, `source: spec 269`); `build.yml`, `build-pr.yml`, `ship.yml` entries for new or reworded sentences; `register.yml` hard key `acceptance-tests-fixed` source adds spec 269. The PR-gate hint is code, not a prompt (design.md Decisions).
- Prompt size: keep the changed prompts at or below their bytes before the change by tightening their own wording; only if that cannot hold, run the two benchmarks and `cplat platform rules rebaseline --reason "<why>"` (writes `register.yml`).
- `docs/specs/239-…/spec.md`: one Changelog line `- <date> AC-239.3's revert-and-escalate of a refused --defer is narrowed by AC-269.1: with an independent review verdict wrong the run records a correction instead; its refusal reasons and exit codes stay` (no `approved` prefix, no criterion edit).
- `docs/unattended-delivery.md`, "What a run no longer asks": corrections (review, `--correct`, `cplat spec corrections add`, the one approval before the merge, `cplat dispatch answer --question C<n>`, renamed paths).
- Version: component 1.37.0 → 1.38.0 in `marketplace.json` and `plugin.json` (the next minor if main moved). Fragment per `docs/changelog.d/README.md`, with "Update the plugins (`/plugin marketplace update`)".

**Done when:** `cplat platform rules check` passes (it resolves `cplat spec corrections`, built in t7), `cplat platform pr-check` reports no version, fragment or rules-baseline error, `cplat spec check 239-unattended-runs-record-a-deferred` passes, the prompt-structure tests pass (`cplat quiet test-fast -- tests/cplat/test_lean_prompts.py tests/cplat/test_239_prompts.py tests/cplat/test_200_prompts.py`), and the acceptance tests of the covered criteria that read the prompts pass.
