---
spec_id: 275-unattended-runs-apply-a-recorded-frozen
shape: platform
spec_hash: ee7c514b8948
summary: --defer applies a one-to-one retag that an approved spec on the default branch records, or that the person's trusted answer settles; Changelog answers count only from the default branch or a dispatch-answer commit; frozen-test stops of one spec fold into one need with a question per file, answered with dispatch answer --question <file>; the runs report and retro count each frozen-test decision once
tasks:
  - id: t1
    title: Answer-commit ledger, spec for answers and trusted Changelog answers
    files: [scripts/cplat/answer_records.py, tests/cplat/test_answer_records.py]
    covers: [AC-275.2, AC-275.3, AC-275.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: One-to-one retag pairs and their record in a spec on the default branch
    files: [scripts/cplat/testdiff_retag.py, tests/cplat/test_testdiff_retag.py]
    covers: [AC-275.1, AC-275.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Open refusals, the spec need's fold and the decision fold; run rows carry frozen refusals
    files: [scripts/cplat/frozen_need.py, scripts/cplat/runlist.py, tests/cplat/test_frozen_need.py]
    covers: [AC-275.5, AC-275.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: test-diff --defer applies a recorded retag, reads trusted answers and enriches refusals
    files: [scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, tests/cplat/test_1408_defer_answer.py, tests/cplat/test_testdiff_defer_retag.py]
    covers: [AC-275.1, AC-275.2, AC-275.3, AC-275.4, AC-275.8]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t5
    title: cplat needs shows one escalation need per spec for frozen-test stops
    files: [scripts/cplat/needs.py, tests/cplat/test_needs_frozen.py]
    covers: [AC-275.5]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t6
    title: dispatch answer --question <file>, answer commits recorded and passed to remote runners
    files: [scripts/cplat/dispatch_answer.py, scripts/cplat/dispatch.py, scripts/cplat/dispatch_units.py, scripts/cplat/dispatch_claim.py, scripts/cplat/dispatch_build_claim.py, tests/cplat/test_dispatch_answer_files.py]
    covers: [AC-275.2, AC-275.6]
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
  - id: t7
    title: Runs report and weekly retro count each frozen-test decision once
    files: [scripts/cplat/runs_report.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_frozen_report.py]
    covers: [AC-275.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t8
    title: Test-approval prompt, register sources, spec 239 note, ADR-152 amendment, docs, version and changelog
    files: [plugins/component/references/build-test-approval.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/register.yml, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/adr/152-deferred-test-approval-is-a-recorded-exception.md, docs/dispatch.md, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/275-recorded-frozen-test-approval.added.md]
    covers: [AC-275.1, AC-275.2, AC-275.6]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 275 Unattended runs apply a recorded frozen-test approval

Levels: t1, t2, t8 (parallel) → t3, t4 (parallel; disjoint files) → t5, t6, t7 (parallel; disjoint files). The contract is `design.md`, section Contract; each task copies the parts it touches. The logic lives in three new modules (`answer_records`, `testdiff_retag`, `frozen_need`). `testdiff_defer.py`, `needs.py`, `dispatch_answer.py` and the report modules each belong to one task, so no two tasks share a file. The refusal-item keys (`sha256`, `proposed`, `diff`, `spec`) are fixed by the contract: t3 reads them from records and does not import t4's code.

## t1 — Answer-commit ledger, spec for answers and trusted Changelog answers

**Files:** scripts/cplat/answer_records.py, tests/cplat/test_answer_records.py
**Covers:** AC-275.2, AC-275.3, AC-275.6
**Goal:** the record of which Changelog answers the person made. It is a ledger of the commits `cplat dispatch answer` wrote, plus the default-branch lines. On top of it sit the lookup of the spec whose answers count (AC-275.3) and the newest-first list of trusted answers that `--defer` reads.

**Implementation notes:**
- `answer_records.py` (new), the API of design.md "answer_records.py". Ledger `<runs state dir>/answer-commits.json` with lock `.answer-commits.lock` and atomic write. Follow `testdiff_defer`'s `_lock`/`_read`/`_write` pattern; reuse `testdiff_defer._now`. Do not import `testdiff_defer` at module level: it will import this module.
- `commits(repo, spec)`: ledger commits of `(repo, spec)` plus `CPLAT_ANSWER_COMMITS` (split on commas and white space; keep only `^[0-9a-f]{7,40}$`), deduplicated in that order.
- `default_ref(root)`: `git symbolic-ref -q refs/remotes/origin/HEAD`, else `refs/remotes/origin/main` if `git rev-parse --verify -q` resolves it, else `main`, else None. No fetch.
- `spec_for_answers(root, red)`, in the Words order: ship state `spec` (read `<git dir>/cplat-ship.json` through `core.git_dir`); the red commit's subject matching `acceptance tests for (\d{3,}-[\w-]+|\d{3,})\b`; the branch `feature/<id>`. A bare number becomes the one `docs/specs/<NNN>-*` directory. The id must have `docs/specs/<id>/spec.md` at HEAD or at the default ref.
- `trusted_answers(root, spec_id)`: parse answer lines with `testdiff_defer._CHANGELOG_ANSWER` (import it inside the function). Read the default-ref lines (`git show <D>:docs/specs/<id>/spec.md`) and the `+` lines each recorded commit adds (`git show --format= -U0 <c> -- <spec.md>`, only for ancestors of HEAD). Return the texts newest first, as design.md "Trusted answer lines" orders them.
- Tests: a git repo with a bare origin. Cover a line on `origin/main`; a line a recorded commit added on the feature branch; a line the branch added by itself (not trusted); a recorded commit that is not an ancestor of HEAD; `CPLAT_ANSWER_COMMITS` (including junk values); each source of `spec_for_answers` and its None case.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_answer_records.py` passes, along with the acceptance tests for AC-275.3 that need only this module.

## t2 — One-to-one retag pairs and their record in a spec on the default branch

**Files:** scripts/cplat/testdiff_retag.py, tests/cplat/test_testdiff_retag.py
**Covers:** AC-275.1, AC-275.4
**Goal:** pure functions that tell whether a test's criterion-id change is a one-to-one retag at the same places, and which approved spec on the default branch records each pair.

**Implementation notes:**
- `testdiff_retag.py` (new), the API and algorithm of design.md "testdiff_retag.py". Use `spec.AC_ANY`, `spec.AC_LINE`, `spec.sections`, `spec_replace.SUPERSEDED` and `spec_replace.MARKER`, imported inside functions (`spec` imports lazily too).
- `pairs`: compare the occurrence sequences position by position. Return None for unequal lengths, a removed id with no partner, an added id with no partner, or an id that meets two different partners.
- `recorded_in`: list `docs/specs/` at the ref with `git ls-tree --name-only <ref> docs/specs/` (take the basename of each entry), and read the text with `git show <ref>:docs/specs/<dir>/spec.md`. Read the front-matter status with `spec.FRONT`. Accept only `approved`, `building` or `done`. Look for the strike line first (spec of `a`), then the `(replaces AC-a)` marker on the active `AC-b` bullet (spec of `b`). Takes `default_ref` as a parameter so this module does not import `answer_records`.
- `apply` replaces by match span, last match first, so offsets stay valid.
- Tests: equal ids → `[]`; one pair; two pairs; merged ids, dropped id, added id and a swap at other places → None; `AC-007.1` vs `AC-007.10` boundaries; a strike line and a marker found on `origin/main`; a draft spec and a spec found only on the feature branch → None.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_testdiff_retag.py` passes.

## t3 — Open refusals, the spec need's fold and the decision fold; run rows carry frozen refusals

**Files:** scripts/cplat/frozen_need.py, scripts/cplat/runlist.py, tests/cplat/test_frozen_need.py
**Covers:** AC-275.5, AC-275.7
**Goal:** one module that turns run records into the spec need (questions keyed by file) and the decision counts with repeats folded; run rows expose the open refusals that `cplat needs` and `dispatch answer` use.

**Implementation notes:**
- `frozen_need.py` (new), the API of design.md "frozen_need.py". `open_refusals(rec)`: the newest item per file of `deferred_test_refusals` with a `sha256`, minus files that have a later `deferred_test_approvals` item (compare `at`). The output fields are listed in "Run rows".
- `is_frozen_stop`: the effective cause is `decision` (`runs_report.effective_escalation` for records; a row's `escalation.cause`) and the escalation reason contains `STOP`.
- `group(items, rows)`: build the item of design.md "cplat needs" for each `(repo, spec)` whose escalation items' runs are frozen-test stops with open refusals (their own and descendants' by `parent` chain). Keep every other item as it is. `answered` comes from `answer_records.answered`. Drop a question when `corrections.entries(repo, spec)` has a newer entry for the file. Drop an item that has no question left.
- `spec_questions(rows, repo, spec_id)`: the same questions without the item, for `dispatch answer`.
- `fold(groups)`: as design.md says: time order, keys `(repo, spec, file, sha256)`, `folded` indices.
- `runlist.row`: add `"frozen_refusals": frozen_need.open_refusals(rec)`. Import inside `row` if a cycle appears; `frozen_need` must not import `runlist` at module level.
- Tests: items with and without `sha256`; a refusal later accepted in the same record; two runs of one spec folding to one item with a question per file; a repeat of the same sha256 adding nothing; a changed sha256 replacing the question (newest wins); an escalation with another reason staying its own item; the corrections-ledger drop; `fold` counts over records and over multi-record groups.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_frozen_need.py tests/cplat/test_runlist.py` passes.

## t4 — test-diff --defer applies a recorded retag, reads trusted answers and enriches refusals

**Files:** scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, tests/cplat/test_1408_defer_answer.py, tests/cplat/test_testdiff_defer_retag.py
**Covers:** AC-275.1, AC-275.2, AC-275.3, AC-275.4, AC-275.8
**Goal:** `--defer` applies a one-to-one retag that a spec on the default branch records or the person's trusted answer settles, then judges the rest by the unchanged AC-239 rules. Answers are read only from the resume and the trusted Changelog lines of the spec found by AC-275.3. Every refusal records what the spec need needs.

**Implementation notes:**
- `judge_recorded(root, old, new, f, answer) -> (ok, rule_or_reason, retag)` exactly as the pseudocode of design.md "test-diff --defer". `judge()` stays byte-for-byte the same in behaviour (`--correct` and `split_revert` call it).
- `_spec_answers` becomes `answer_records.trusted_answers(root, S)`, where `S = answer_records.spec_for_answers(root, red)`. Pass `red` through `defer` → `answer_for` → `answers_about`; keep the old signatures working with `red=None`, which falls back to the ship state. With no `S`, print the `no spec found for recorded answers` line before the file's verdict and use `answer = None` (the resume's answer is not read either).
- Output: the retag suffixes of design.md. `_record` and `_upsert` store `retag` on the run-record item and the ledger entry.
- `_refused(root, f, task, why, sha256=, proposed=, diff=, spec=)`: compute `sha256` from the raw bytes before any put-back.
- `escalate_hint`: the retag question for `(no spec or answer records …)`. Every other reason is unchanged (keep `test_1513_person_only_stops.py` green).
- `_spec_id` tries `spec_for_answers` before `judged_specs`.
- `spec.py`: only the `fix:` line of the #983 refusal (design.md "--approve unattended"); the first line stays.
- `tests/cplat/test_1408_defer_answer.py`: its `spec_answers` helper records the commit with `answer_records.record(...)`, the way `dispatch answer` now does. Add one case where a commit the run made itself is not found.
- `tests/cplat/test_testdiff_defer_retag.py` (unit level): a retag recorded by a strike line and by a marker; a retag plus a helper fix (A3); an unrecorded retag with an affirmative answer (rule `answer`), with a rejecting answer and with no answer; a merged id refused even with an answer; a removed test and an added skip refused alongside a recorded retag; `--correct` unchanged on a retag (`testdiff_correct`).

**Done when:** `cplat quiet test-fast -- tests/cplat/test_testdiff_defer_retag.py tests/cplat/test_1408_defer_answer.py tests/cplat/test_239_defer.py tests/cplat/test_269_correct.py tests/cplat/test_1513_person_only_stops.py` passes, along with the acceptance tests for AC-275.1 to AC-275.4 and AC-275.8.

## t5 — cplat needs shows one escalation need per spec for frozen-test stops

**Files:** scripts/cplat/needs.py, tests/cplat/test_needs_frozen.py
**Covers:** AC-275.5
**Goal:** both `collect_repo` and `_collect` fold frozen-test escalations into the spec need; the text form lists its questions.

**Implementation notes:**
- After `_escalations(rows, …)` in `collect_repo` and `_collect`: `items = frozen_need.group(items, rows)` (on the escalation items only; the other kinds are untouched).
- `render`: after an item line, one `  question <file>: <reason>` line per question, plus ` (answered)` when answered. The count line still counts items.
- The `escalation` kind and the item keys stay those other readers use (`object.run_id`, `command`, `cause`, `since`), so `dispatch inbox`, notify and `cplat next` keep working.
- Tests: rows of two escalated runs of one spec (a ship run and a dispatch unit) with refusals of the same file at the same sha256 and of a second file → one item, two questions, both runs named, the command `cplat dispatch answer spec-<NNN> --question <file> …`; plus an escalation of the same spec with another reason that stays separate. Check `--json` and text.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_needs_frozen.py tests/cplat/test_needs.py` passes, along with the acceptance tests for AC-275.5.

## t6 — dispatch answer --question <file>, answer commits recorded and passed to remote runners

**Files:** scripts/cplat/dispatch_answer.py, scripts/cplat/dispatch.py, scripts/cplat/dispatch_units.py, scripts/cplat/dispatch_claim.py, scripts/cplat/dispatch_build_claim.py, tests/cplat/test_dispatch_answer_files.py
**Covers:** AC-275.2, AC-275.6
**Goal:** the person answers each file question of the spec need once. The answer becomes a Changelog line that `--defer` trusts, because its commit is in the ledger (and reaches remote runners as `CPLAT_ANSWER_COMMITS`). The dispatcher item resumes once its files are answered.

**Implementation notes:**
- `_question_arg` returns a third form, a file. Change the `--question` help in `dispatch.py` to `K|C<n>|<file>`.
- `_answer_file(repo, slug, key, worktree, unit, state, file, text, save_answers=None, after_commit=None)` for local and remote (`_answer_remote` routes to it like `_answer_corrections`). Validate against `frozen_need.spec_questions(runlist.collect(30, repo=slug, spec=spec_id)["runs"], slug, spec_id)`. Write the Changelog line with `specmod.add_changelog`, commit with `spec_pr._git_ok(..., "commit", "-s", ...)`, call `answer_records.record`, set `answers[file]`, decide the resume and build the output as design.md "dispatch answer --question <file>" says.
- `_answer_spec`: after its commit, when the `unchanged` path wrote the `approved by the user:` line, call `answer_records.record(slug, spec_id, sha, unit_name, text)`.
- `dispatch_units.stop_answer`: file keys as `<text> (<file>)`, after the numbered keys, sorted by path.
- `dispatch_claim._hand_out`: `"answer_commits": answer_records.commits(slug, cand.spec_id) if cand.spec_id else []` in the claim record. `dispatch_build_claim._env`: drop an inherited `CPLAT_ANSWER_COMMITS`; set it from `doc.get("answer_commits")` when non-empty.
- Tests (seams as in `test_269_dispatch.py` / `test_193_answer.py`): a local escalated unit with two file questions. Answering one writes one line and one ledger entry and keeps the item held. Answering the second resumes it. An unknown file gives exit 1 with the list. The remote path pushes and records `answer_commit`. The claim doc and the build-claim env carry the commits. `stop_answer` formats file keys.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_dispatch_answer_files.py tests/cplat/test_193_answer.py tests/cplat/test_269_dispatch.py tests/cplat/test_265_remote_flow.py` passes, along with the acceptance tests for AC-275.6.

## t7 — Runs report and weekly retro count each frozen-test decision once

**Files:** scripts/cplat/runs_report.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_frozen_report.py
**Covers:** AC-275.7
**Goal:** `cplat platform runs report` prints and returns `frozen_test_decisions`, and the retro's `escalations.decision` leaves out repeated frozen-test stops.

**Implementation notes:**
- `runs_report.aggregate`: `out["frozen_test_decisions"]` right after `spec_corrections`, from `frozen_need.fold([[r] for r in sorted(kept, key=ended_at)])` without `folded`. Text: `frozen-test decisions: <n> over <s> specs (repeats folded: <r>)` right after the `spec corrections:` line, always printed.
- `retro_report._escalations`: compute `folded` per week from `frozen_need.fold(stops)` and leave those stops out of the `decision` cause's count and reasons. The other causes are unchanged.
- `tests/cplat/test_runs_report.py`: the key-order list at its JSON test gains `frozen_test_decisions` after `spec_corrections`.
- `tests/cplat/test_frozen_report.py`: three escalated records of one spec refusing the same file and sha256, plus one of another file → decisions 2, specs 1, repeats folded 2. A changed sha256 is a new decision. The retro's `escalations.decision` count drops by the folded stops. Old records without `sha256` change nothing.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_frozen_report.py tests/cplat/test_runs_report.py tests/cplat/test_269_report.py tests/cplat/test_239_report.py` passes, along with the acceptance tests for AC-275.7.

## t8 — Test-approval prompt, register sources, spec 239 note, ADR-152 amendment, docs, version and changelog

**Files:** plugins/component/references/build-test-approval.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/register.yml, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/adr/152-deferred-test-approval-is-a-recorded-exception.md, docs/dispatch.md, docs/unattended-delivery.md, .claude-plugin/marketplace.json, plugins/component/.claude-plugin/plugin.json, docs/changelog.d/275-recorded-frozen-test-approval.added.md
**Covers:** AC-275.1, AC-275.2, AC-275.6
**Goal:** the build prompt and the docs say what `--defer` now applies and how the person answers a spec need. Spec 239 and ADR-152 record the narrowing. The prompt bytes do not grow, so no baseline raise is needed.

**Implementation notes:**
- `build-test-approval.md` line 11: the parenthesis becomes `(every test, id and assertion kept, a retag a spec records, or an answer naming the file)`. Line 13 becomes `- Exit 1 → the file is back (no git); run its \`escalate:\` line (cause \`decision\`), since a person decides.` (the printed line is already the full command). Net bytes must not rise. The hard rule R1 sentence is unchanged (design.md, departure).
- Register: `build-test-approval.yml` R1 `source` and `register.yml` `hard.acceptance-tests-fixed.source` gain `spec 275`.
- Spec 239 Changelog: `- 2026-12-29 AC-239.3's criterion-ids refusal is narrowed by AC-275.1 and AC-275.2: a one-to-one retag an approved spec on the default branch records, or the person's recorded answer settles, is applied as a deferred approval; its refusal reasons, order and exit codes stay`.
- ADR-152: append `## Amendment (spec 275, 2026-12-29)`. A one-to-one retag is a deferred approval when a spec on the default branch records it or the person's answer settles it. A Changelog answer counts only from the default branch or a `cplat dispatch answer` commit. Merged, dropped or added ids stay refused.
- `docs/dispatch.md`: the `answer` row gets `--question K\|C<n>\|<file>` and one clause: a file question (a spec's frozen-test need) records the answer in the spec's Changelog, and the item goes on once its files are answered. `docs/unattended-delivery.md` "What a run no longer asks": one paragraph on the recorded retag, the trusted answers and the one need per spec.
- Bump `component` minor (1.39.0 → 1.40.0) in `plugin.json` and its `marketplace.json` entry. Changelog fragment per `docs/changelog.d/README.md`.

**Done when:** `devbox run validate` and `cplat platform rules check` pass (the prompt baseline is not raised), and `cplat platform pr-check` finds the fragment and the version bump.
