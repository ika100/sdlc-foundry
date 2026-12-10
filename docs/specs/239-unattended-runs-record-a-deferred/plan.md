---
spec_id: 239-unattended-runs-record-a-deferred
shape: platform
spec_hash: c349a3d20284
summary: Unattended runs record a frozen-test fix as a deferred approval when code finds every test, id and assertion kept (or an answer named the file); the PR lists it, the land merges, the user confirms or reverts later, the report counts it
tasks:
  - id: t1
    title: test-diff --defer judges, records and refuses a frozen-test change
    files: [scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, scripts/cplat/ship.py]
    covers: [AC-239.1, AC-239.2, AC-239.3, AC-239.4, AC-239.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Runs report counts deferred test approvals and their share
    files: [scripts/cplat/runs_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py]
    covers: [AC-239.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: cplat spec deferred lists, confirms, reverts and restores
    files: [scripts/cplat/spec_deferred.py, scripts/cplat/spec.py, scripts/cplat/runs.py]
    covers: [AC-239.5, AC-239.6, AC-239.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: PR block Deferred test approvals and the land's pending line
    files: [scripts/cplat/deferred_pr.py, scripts/cplat/ship.py, scripts/cplat/pr_open.py]
    covers: [AC-239.4, AC-239.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: Build, ship and reviewer prompts, register, docs, versions and changelog
    files: [plugins/component/references/build-test-approval.md, plugins/component/references/build-tighten.md, plugins/component/commands/build.md, plugins/component/commands/ship.md, plugins/svc/agents/reviewer.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/plugins/component/references/build-tighten.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/plugins/svc/agents/reviewer.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, docs/changelog.d/1300-deferred-test-approvals.added.md]
    covers: [AC-239.1, AC-239.2, AC-239.3, AC-239.5]
    parallel_safe: false
    depends_on: [t2]
    done: true
---

# Plan — 239 Unattended runs record a deferred approval when they fix a defective frozen acceptance test

Levels: t1, t4 (parallel) → t2, t3 (parallel; disjoint files) → t5. The contract is `design.md`, section Contract; each task copies the parts it touches. t4 depends on nothing: it reads the run-record fields and follow-up lines the contract fixes.

## t1 — test-diff --defer judges, records and refuses a frozen-test change

**Files:** scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, scripts/cplat/ship.py
**Covers:** AC-239.1, AC-239.2, AC-239.3, AC-239.4, AC-239.10
**Goal:** `cplat spec test-diff --defer FILE... --task T --reason R` behaves exactly as design.md's contract: the order of checks (exit 2, attended exit 1), the judgement with the two rules and the refusal order of AC-239.3, the output lines including the `escalate:` hint, and the three records of an accepted file (approvals file `kind: deferred`, ledger entry, run-record `deferred_test_approvals` item with the diff summary); a later plain `test-diff` reports `deferred approval (rule: <rule>): <reason>` for exactly that content.

**Implementation notes:**
- `testdiff_defer.py` (new): `unattended()`, `judge(old, new, f, answer) -> (ok, rule|reason)`, `diff_summary(old, new) -> str`, `answer_for(root, f) -> str | None`, `last_accepted(root, red, f) -> str | None` (reuse `spec._approved_text` and `git show`), `defer(root, red, files, task, reason) -> list[(file, ok, text)]`, the ledger (`entries`, `pending_count`, `update`; atomic write under a lock in `runs.state_dir()`), the escalate-hint line. Reuse spec.py's `_test_names`, `AC_ANY`, `_SKIPS`, `_ASSERTS`, `_assert_lines`; copy none.
- `before_blob`: `git hash-object -w --stdin` of the last accepted content; `previous_approval`: the approvals-file record it replaces (or null).
- Run-record writes through `runs.mutate(runs.current_run(root), …)`, upserting by `file`; refusals append `deferred_test_refusals`; a missing run is never an error.
- `spec.py`: `--defer` flag (`nargs="*"`) and its route before the plain `test-diff` route, after base resolution; `test_diff`'s accepted-record line names `deferred approval (rule: <rule>)` for `kind: deferred`; the `--approve` refusal uses `testdiff_defer.unattended()` and the new `fix:` text, first line unchanged (AC-239.10); `--reason` help mentions `--defer`. Keep `test_diff`'s structure otherwise untouched (spec 230 adds a path there).
- `ship.py`: `_resume_escalated` copies `st["questions"]` into `resumed_from["questions"]`; where `start` appends a resume answer, also set `resumed_from["answer"]` when `resumed_from` exists. Nothing else in ship.py (t3 owns the PR and land changes).

**Done when:** the acceptance tests of AC-239.1, AC-239.2, AC-239.3, AC-239.10 and the record part of AC-239.4 pass, and the existing test-diff tests pass (`cplat quiet test-fast -- tests/cplat/test_headless_cannot_approve_983.py tests/cplat/test_165_test_problems.py tests/cplat/test_179_type_only.py tests/cplat/test_200_helper_fix.py tests/cplat/test_spec_324.py tests/cplat/test_211_test_diff.py` plus the 239 tests).

## t4 — Runs report counts deferred test approvals and their share

**Files:** scripts/cplat/runs_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py
**Covers:** AC-239.9
**Goal:** `cplat platform runs report` prints `deferred test approvals: <n> (assertions kept <a>, answer <b>; confirmed <c>, reverted <r>, pending <p>)` and `deferred share of frozen-test changes: <x> %` (or `none`), and `--json` has `deferred_test_approvals` with the counts, `refused_escalations` and `deferred_share` (`null` when both counts are 0), as in design.md.

**Implementation notes:**
- `aggregate_deferred(kept, followups) -> dict`: status from the newest `deferred-test-approval` follow-up for `(run_id, "deferred:<file>")`, else the item's; refused escalations = records whose `effective_escalation(r).cause == "decision"` and with a non-empty `deferred_test_refusals`.
- Append the key after `pr_wait_outcome` (before the conditional `validation`); text lines after the unattended-ships block.
- Update the key-order assertions in the two existing report tests (`list(agg)` in `test_runs_report.py`, the `[-7:-5]` slice in `test_runs_report_unclassified.py`) with an `AC-239.9 appends deferred_test_approvals` comment.

**Done when:** the acceptance tests of AC-239.9 pass and the existing runs-report tests pass (`cplat quiet test-fast -- tests/cplat/test_runs_report.py tests/cplat/test_runs_report_unclassified.py tests/cplat/test_238_retro.py`).

## t2 — cplat spec deferred lists, confirms, reverts and restores

**Files:** scripts/cplat/spec_deferred.py, scripts/cplat/spec.py, scripts/cplat/runs.py
**Covers:** AC-239.5, AC-239.6, AC-239.7
**Goal:** `cplat spec deferred <spec> [--json] [--reviewer]`, `confirm <spec> <file> --reason`, `revert <spec> <file>` and `restore <spec> <file> --finding` behave exactly as design.md's contract: refusals in an unattended session, unknown spec and no pending entry; confirm records the user approval (A7) and comments on the run's PR; revert commits on the open PR's branch or opens `test(<NNN>): revert deferred change to <file>` after the merge, in a temporary worktree; restore puts back the last accepted content and marks the entry reverted for the build.

**Implementation notes:**
- `spec_deferred.py` (new): `add_parser(sub)` (positional `spec`, optional action `confirm|revert|restore` and `file`, `--reason`, `--finding`, `--json`, `--reviewer`) and `main(ns, root) -> int`, following the `spec_ux` / `spec_priority` pattern; `spec.py` only registers and routes it.
- Ledger access only through `testdiff_defer` (`entries`, `update`); approvals-file writes with the entry's `sha256` (confirm) or `previous_approval` (revert, restore), never by hashing the working tree.
- PR lookup: `gh pr list --head <branch> --state all --json url,state --limit 1`; comments with `gh pr comment`; failures of `gh` print a `note:` and do not undo the status change of confirm.
- Revert: `git worktree add` in a temp dir, `git cat-file blob <before_blob>`, `git commit -s`, push, `gh pr create` (merged case), `git worktree remove --force` in a `finally`; default branch from `refs/remotes/origin/HEAD`, else `main`; title shortened with `pr_rules.fit` only when `pr_rules.title_error` flags it.
- `runs.py`: `deferred_followup(run_id, file, status, reason, ref)` per the contract (signature `deferred:<file>`), reusing `_buffer_followups`; restore also sets the active run record item's status via `mutate`.

**Done when:** the acceptance tests of AC-239.6, AC-239.7 and the command part of AC-239.5 (`--reviewer` lines, `restore`) pass.

## t3 — PR block Deferred test approvals and the land's pending line

**Files:** scripts/cplat/deferred_pr.py, scripts/cplat/ship.py, scripts/cplat/pr_open.py
**Covers:** AC-239.4, AC-239.8
**Goal:** the PR a run opens (`cplat component ship pr`, `cplat pr open`) carries the marked `Deferred test approvals` block of design.md, listing each entry with file, task, rule, reason, diff summary and the confirm and revert commands; `cplat component ship land` merges with pending entries and prints `merged with <n> pending deferred test approval(s): confirm or revert with cplat spec deferred <spec>`.

**Implementation notes:**
- `deferred_pr.py` (new): `START`/`END` markers, `section(repo, spec_id) -> str | None` from `testdiff_defer.entries(runs.repo_slug(repo), spec_id)`, values through `feedback.redact`; `apply(body, section)` replaces an earlier block, else inserts after `runs_built.END`, else appends.
- `ship.py`: in `pr`, apply the deferred block after `_built_block` and write the body file when it changed (a failure is a `note:` line, as `_built_block`); in `_merged`, append the pending line when `testdiff_defer.pending_count(...) > 0`. `--no-merge` path unchanged.
- `pr_open.py`: apply the same block after `_how_built`, never failing the PR (a `note:` on error).

**Done when:** the acceptance tests of AC-239.8 and the PR part of AC-239.4 pass, and the existing ship and pr-open tests pass (`cplat quiet test-fast -- tests/cplat/test_runs_built_133.py` plus the ship/pr-open tests `cplat component build tests 239 t3` prints).

## t5 — Build, ship and reviewer prompts, register, docs, versions and changelog

**Files:** plugins/component/references/build-test-approval.md, plugins/component/references/build-tighten.md, plugins/component/commands/build.md, plugins/component/commands/ship.md, plugins/svc/agents/reviewer.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/plugins/component/references/build-tighten.yml, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/plugins/svc/agents/reviewer.yml, docs/rules/register.yml, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, docs/changelog.d/1300-deferred-test-approvals.added.md
**Covers:** AC-239.1, AC-239.2, AC-239.3, AC-239.5
**Goal:** an unattended build or ship sends each `changed —` test-diff line to `--defer` before it reverts and escalates (with the printed `escalate:` line, so a suggested answer states the change), applies an answer that names the file and defers again, gives the reviewer `DEFERRED` lines, and on a `DEFERRED LOOSER` item restores the file, commits and escalates; the reviewer flags looser deferred changes and lists the rest in `verification.md`. Ships as component 1.32.0 and svc 4.18.0 with a changelog fragment.

**Implementation notes:**
- `build-test-approval.md`: narrow the hard rule to "only the user approves with `--approve`" and add the unattended path: `cplat spec test-diff --defer <file>... --task <task> --reason '<the defect>'`; exit 0 → go on (the PR lists it); exit 1 → revert the change and escalate cause `decision` with the `escalate:` line it printed; a run resumed with an answer naming the file applies the answer and defers again. Keep the words `--approve` and `approved_test_diffs` (pinned by `test_lean_prompts.py`).
- `build-tighten.md` harness-fix paragraph and `ship.md` phase `pr`: "any other `changed —` line" → `build-test-approval.md` (unattended: `--defer`) instead of revert-and-escalate.
- `build.md` 2.4 step 2 and Phase 3 step 4: the unattended `changed —` route is `build-test-approval.md`. Phase 4 step 2: `DEFERRED` = the lines of `cplat spec deferred <id> --reviewer`; step 3: a `NOT MET` item marked `DEFERRED LOOSER` → `cplat spec deferred restore <id> <file> --finding '<finding>'`, commit, escalate cause `decision` naming file and finding.
- `reviewer.md`: input `DEFERRED`; a deferred change that makes a test of its criterion check less (looser comparison, assertion that cannot fail, fixture data that no longer reaches the asserted behaviour) is `NOT MET` with `DEFERRED LOOSER`; with `DEFERRED` not `none`, `verification.md` gets `## Deferred test approvals` (file, rule, reason, looser or not); the reply's `NOT MET` line shows the marker.
- Register (spec 168): update `build-test-approval.yml` R1 text and the `acceptance-tests-fixed` hard key's `source` (add spec 239) in `register.yml`; new or reworded sentences get entries (next free `R<n>`, `practice`, `source: spec 239`); every new sentence carries its reason clause.
- Prompt size: keep the changed prompts at or below their bytes before the change by tightening their own wording; only if that cannot hold, run the two benchmarks and `cplat platform rules rebaseline --reason "<why>"` (writes `register.yml`).
- `docs/unattended-delivery.md`, "What a run no longer asks": a bullet for deferred test approvals (the two rules, the PR section, `cplat spec deferred confirm|revert`, not blocking the merge).
- Versions: component 1.31.3 → 1.32.0, svc 4.17.1 → 4.18.0 in `marketplace.json` and both `plugin.json` (take the next minor if main moved). Fragment per `docs/changelog.d/README.md`, ending `(#1300).`, with "Update the plugins (`/plugin marketplace update`)".

**Done when:** `cplat platform rules check` passes (it resolves `cplat spec deferred`, built in t2), `cplat platform pr-check` reports no version, fragment or rules-baseline error, the prompt-structure tests pass (`cplat quiet test-fast -- tests/cplat/test_lean_prompts.py tests/cplat/test_200_prompts.py tests/cplat/test_165_test_problems.py tests/cplat/test_179_type_only.py`), and the acceptance tests of the covered criteria that read the prompts pass.
