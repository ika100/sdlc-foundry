---
spec_id: 296-apply-a-recorded-approval-for-a-frozen
shape: platform
spec_hash: 0eec7957dd1f
summary: A person-only frozen-test refusal asks one question naming the file, line ranges and content sha256, and keeps the proposal; the person's own approve or reject through cplat dispatch answer is a content-bound, trusted Changelog answer that every later run applies or refuses by sha256; unattended answers never count; coders report frozen tests they judge wrong; the runs report and the retro count applied, asked and rejected
tasks:
  - id: t1
    title: Person-only rule, line ranges, question, bound answers, kept proposal and the applied record
    files: [scripts/cplat/testdiff_person.py, scripts/cplat/answer_records.py, scripts/cplat/runs.py, tests/cplat/test_testdiff_person.py, tests/cplat/test_answer_records.py]
    covers: [AC-296.1, AC-296.3, AC-296.4, AC-296.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Runs report and weekly retro count frozen-test approvals applied from recorded answers
    files: [scripts/cplat/runs_report.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py, tests/cplat/test_frozen_report.py]
    covers: [AC-296.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: Coder prompts report frozen tests they judge wrong; test-approval reference; register; plugin versions
    files: [plugins/svc/agents/coder.md, plugins/svc-java/agents/coder.md, plugins/svc-go/agents/coder.md, plugins/svc-ts/agents/coder.md, plugins/svc-dotnet/agents/coder.md, plugins/web/agents/coder.md, docs/rules/plugins/svc/agents/coder.yml, docs/rules/plugins/svc-java/agents/coder.yml, docs/rules/plugins/svc-go/agents/coder.yml, docs/rules/plugins/svc-ts/agents/coder.yml, docs/rules/plugins/svc-dotnet/agents/coder.yml, docs/rules/plugins/web/agents/coder.yml, plugins/component/references/build-test-approval.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/register.yml, plugins/svc/.claude-plugin/plugin.json, plugins/svc-java/.claude-plugin/plugin.json, plugins/svc-go/.claude-plugin/plugin.json, plugins/svc-ts/.claude-plugin/plugin.json, plugins/svc-dotnet/.claude-plugin/plugin.json, plugins/web/.claude-plugin/plugin.json, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-296.5, AC-296.7, AC-296.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t7
    title: ADR-152 amendment, spec 239 and 275 notes, dispatch and unattended docs, changelog fragment
    files: [docs/adr/152-deferred-test-approval-is-a-recorded-exception.md, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/specs/275-unattended-runs-apply-a-recorded-frozen/spec.md, docs/dispatch.md, docs/unattended-delivery.md, docs/changelog.d/296-recorded-frozen-test-approval.added.md]
    covers: [AC-296.3, AC-296.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: test-diff --defer applies or refuses a recorded bound answer and asks the person-only question; test-diff passes it
    files: [scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, tests/cplat/test_testdiff_defer_person.py, tests/cplat/test_testdiff_defer_retag.py, tests/cplat/test_1513_person_only_stops.py]
    covers: [AC-296.1, AC-296.3, AC-296.4, AC-296.5, AC-296.6, AC-296.9]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: The spec need's person-only questions carry text, sha256 and lines; the kept proposal is found
    files: [scripts/cplat/frozen_need.py, scripts/cplat/needs.py, tests/cplat/test_frozen_need.py, tests/cplat/test_needs_frozen.py]
    covers: [AC-296.2]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: dispatch answer settles a person-only question with the person's approve or reject
    files: [scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_files.py]
    covers: [AC-296.3, AC-296.5, AC-296.6]
    parallel_safe: true
    depends_on: [t1, t3]
    done: true
---

# Plan — 296 Apply a recorded approval for a frozen test change

The levels are t1, t5, t6 and t7 (parallel) → t2 and t3 (parallel, disjoint files) → t4. The contract is in `design.md`, section Contract, and each task copies the parts it touches. The new logic lives in `testdiff_person.py` (t1). `testdiff_defer.py` and `spec.py` (t2), `frozen_need.py` and `needs.py` (t3), and `dispatch_answer.py` (t4) each belong to one task. The record keys (`person_only`, `lines`, `question`, `blob`, `proposal`, the `approved_test_diffs` item with `kind: "answer"`, the `frozen-test-answer` follow-up) are fixed by the contract, so t5 reads them from records without importing t1's code.

## t1 — Person-only rule, line ranges, question, bound answers, kept proposal and the applied record

**Files:** scripts/cplat/testdiff_person.py, scripts/cplat/answer_records.py, scripts/cplat/runs.py, tests/cplat/test_testdiff_person.py, tests/cplat/test_answer_records.py
**Covers:** AC-296.1, AC-296.3, AC-296.4, AC-296.6
**Goal:** one module holds what binds a person's answer to one file and one content. It decides which refusal is person-only, builds the line ranges and the question text, encodes the kept proposal, reads the trusted bound answers (approve or reject, with date and commit), finds a proposal's bytes and records an applied approval as approved by the user.

**Implementation notes:**
- `testdiff_person.py` (new): the API of design.md "testdiff_person.py". Import `spec`, `testdiff_defer` and `answer_records` inside functions, because `testdiff_defer` will import this module.
- `line_ranges`: `difflib.SequenceMatcher(None, a, b, autojunk=False)` over `splitlines()`, as the Words section says (`12-14`, `40`, `after 52`, `1-<n>`, `deleted`).
- `question` builds the exact text of AC-296.1. `suffix` and `BOUND` must round-trip: `BOUND.match(text + suffix(f, r, s))` returns `text`, `f`, `r` and `s`, also when `r` contains `, `.
- `decisions(root, red, f)`: `S = answer_records.spec_for_answers(root, red)`, then `trusted_answer_lines(root, S)`, then keep the lines that match `BOUND` for `f` and that are `approve…` or `reject: <reason>`. Newest first.
- `proposal`: blob, then the file at `d.commit`, then the file at the default ref. Check `content_sha` before returning anything.
- `record_applied`: write the approvals-file record (follow `testdiff_defer._record`'s read-modify-write of `spec._approvals_path`; keep the blob with `testdiff_defer.store_blob`), and `runs.add_to(runs.current_run(root), "approved_test_diffs", {...kind: "answer"})`.
- `passes`: the newest decision for the current sha256. Return text only for `approve`.
- `answer_records.record` gains `lines`, `verdict` and `blob` keyword arguments. `trusted_answer_lines(root, spec_id)` returns `[{"date", "text", "commit"}]`, where `commit` is the recorded commit that added the line, or None for a default-ref line. `trusted_answers` becomes a thin map over it, with the same texts in the same order.
- `runs.frozen_answer_followup`: follow `correction_followup` (`_buffer_followups`, never raises).
- Tests: ranges for replace, insert, pure deletion, a new file and a deleted file; the exact question; `BOUND` round-trip; `person_only` for each refusal kind (`assertion lines changed` and the retag NO_RECORD text are not person-only). Decisions: a bound line from a recorded commit counts; the same line added by an unrecorded commit does not (AC-296.6); a line on `origin/main` counts with `commit=None`; approve and reject parsed; a non-matching file skipped. `proposal` from a blob, from the answer commit and with a wrong sha (None). `record_applied` writes both records. `trusted_answers` is unchanged for spec 275's cases.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_testdiff_person.py tests/cplat/test_answer_records.py tests/cplat/test_275_defer.py tests/cplat/test_1408_defer_answer.py` passes.

## t5 — Runs report and weekly retro count frozen-test approvals applied from recorded answers

**Files:** scripts/cplat/runs_report.py, scripts/cplat/retro_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py, tests/cplat/test_frozen_report.py
**Covers:** AC-296.8
**Goal:** `cplat platform runs report` prints and returns `frozen_test_recorded_approvals` (`applied`, `asked`, `rejected`), and the weekly retro issue shows the same line for its week.

**Implementation notes:**
- `runs_report.aggregate_recorded_approvals(kept, followups) -> dict` and `recorded_approvals_line(d) -> str`, as design.md "cplat platform runs report" says. Each count is distinct per `(repo, spec, file, sha256)`. `rejected` comes from the `frozen-test-answer` follow-ups with `verdict: "reject"` (sort by `at`, as `aggregate_corrections` does).
- `aggregate`: put `out["frozen_test_recorded_approvals"]` right after `frozen_test_decisions`. Add `"frozen-test-answer"` to the follow-up types the generic `follow` dict leaves out (the tuple at the top of `aggregate`).
- Text render: the line right after `frozen-test decisions:`, always printed when the key is present.
- `retro_report`: `rep["frozen_test_recorded_approvals"]` after `rep["spec_corrections"]`. The issue body prints `recorded_approvals_line` after the corrections line, and only when the key is present (older `report.json` files have none).
- `tests/cplat/test_runs_report.py`: the JSON key-order list gains `frozen_test_recorded_approvals` after `frozen_test_decisions`.
- `tests/cplat/test_frozen_report.py`: two records refusing the same file and sha256 person-only, plus one other file → asked 2. One `approved_test_diffs` item with `kind: "answer"`, repeated in two records → applied 1. One reject follow-up in the window and one outside it → rejected 1. A record with `person_only: false` is not counted. The retro body shows the line.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_frozen_report.py tests/cplat/test_runs_report.py tests/cplat/test_275_report.py tests/cplat/test_retro_report.py` passes, along with the acceptance tests for AC-296.8.

## t6 — Coder prompts report frozen tests they judge wrong; test-approval reference; register; plugin versions

**Files:** plugins/svc/agents/coder.md, plugins/svc-java/agents/coder.md, plugins/svc-go/agents/coder.md, plugins/svc-ts/agents/coder.md, plugins/svc-dotnet/agents/coder.md, plugins/web/agents/coder.md, docs/rules/plugins/svc/agents/coder.yml, docs/rules/plugins/svc-java/agents/coder.yml, docs/rules/plugins/svc-go/agents/coder.yml, docs/rules/plugins/svc-ts/agents/coder.yml, docs/rules/plugins/svc-dotnet/agents/coder.yml, docs/rules/plugins/web/agents/coder.yml, plugins/component/references/build-test-approval.md, docs/rules/plugins/component/references/build-test-approval.yml, docs/rules/register.yml, plugins/svc/.claude-plugin/plugin.json, plugins/svc-java/.claude-plugin/plugin.json, plugins/svc-go/.claude-plugin/plugin.json, plugins/svc-ts/.claude-plugin/plugin.json, plugins/svc-dotnet/.claude-plugin/plugin.json, plugins/web/.claude-plugin/plugin.json, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-296.5, AC-296.7, AC-296.9
**Goal:** a coder that judges a frozen test wrong leaves it unchanged and reports `frozen test: <file>:<ranges>: <reason>` once per file. The build quotes those lines in any escalation of that task, hands a person's `reject:` reason to that task's next coder, and knows the person's `approve` answer as a way to approve.

**Implementation notes:**
- Each coder prompt, rule 7 "Acceptance tests are the spec": replace "report a needed test change once as an open question" (and the plugin's equivalent wording) with a clause that leaves the frozen file unchanged and reports one line per file, `frozen test: <file>:<ranges>: <reason>`. Keep the hard-rule phrase `Never edit, skip or weaken them` word for word (register R3). The net prompt bytes must not rise: shorten that rule's own wording to make room. Never run `rules rebaseline`.
- Each `coder.yml`: add a practice entry with the new sentence's text, `source: spec 296`.
- `build-test-approval.md`:
  - The hard rule names the third way: `Only the user approves a test change: with --approve, by answering a correction, or by answering a frozen-test question; never decide yourself…`.
  - The unattended bullets: `Resumed with 'approve' for the file → --defer it again (it applies the person's approve)`; `with 'reject: <reason>', or a --defer line 'rejected by the person' → the task's coder gets "The person rejected the change of <file>: <reason>. Build to the test as it is now."`.
  - Section "A frozen test a task cannot pass": the coder's `frozen test:` lines go to the reviewer as today, and an escalation of that task names each of those lines (file, ranges, reason) in its question.
  - Keep the net bytes within the baseline.
- `build-test-approval.yml` R1: the new text, `source` gains `spec 296`. `register.yml` `hard.acceptance-tests-fixed.source` gains `spec 296`.
- Bump the minor version of `svc`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet`, `web` and `component`, in each `plugin.json` and in its `marketplace.json` entry.

**Done when:** `devbox run validate` and `cplat platform rules check` pass without a baseline raise, along with the acceptance tests for AC-296.7 that read the prompts.

## t7 — ADR-152 amendment, spec 239 and 275 notes, dispatch and unattended docs, changelog fragment

**Files:** docs/adr/152-deferred-test-approval-is-a-recorded-exception.md, docs/specs/239-unattended-runs-record-a-deferred/spec.md, docs/specs/275-unattended-runs-apply-a-recorded-frozen/spec.md, docs/dispatch.md, docs/unattended-delivery.md, docs/changelog.d/296-recorded-frozen-test-approval.added.md
**Covers:** AC-296.3, AC-296.9
**Goal:** the decision record and the docs say that the person's own `approve`, given through `cplat dispatch answer` and bound to one file and one content, is applied by any later run of the spec, and that unattended sessions still never approve.

**Implementation notes:**
- ADR-152: append `## Amendment (spec 296, 2026-12-31)`. A person-only frozen-test change is approved by the person's `approve` answer through `cplat dispatch answer`, from their own session. The answer is bound to the file and the sha256 of the content shown, it is trusted by spec 275's answer-commit rule and it is recorded as approved by the user. An unattended session's or a resume's answer never counts. A `reject:` answer is not asked again for the same content.
- Spec 239 Changelog: `- 2026-12-31 AC-296.3 adds the person's content-bound approve through cplat dispatch answer next to --approve; AC-239.3's refusal reasons and exit codes stay`. Spec 275 Changelog: `- 2026-12-31 AC-296.3 adds the person's content-bound approve of a person-only refusal; AC-275.8 and the one need per spec stay`. Change only the Changelog sections (A7). Run `cplat spec check` on both.
- `docs/dispatch.md`: the `answer` row says that a person-only frozen-test question takes `approve` or `reject: <reason>`, only from the person's own session, and writes the approved content with the answer.
- `docs/unattended-delivery.md` "What a run no longer asks": one paragraph on the person-only question (file, lines, sha256), the bound answer applied by later runs, and rejection.
- Changelog fragment per `docs/changelog.d/README.md`.

**Done when:** `cplat spec check` passes for specs 239, 275 and 296, and `cplat platform pr-check` finds the fragment.

## t2 — test-diff --defer applies or refuses a recorded bound answer and asks the person-only question; test-diff passes it

**Files:** scripts/cplat/testdiff_defer.py, scripts/cplat/spec.py, tests/cplat/test_testdiff_defer_person.py, tests/cplat/test_testdiff_defer_retag.py, tests/cplat/test_1513_person_only_stops.py
**Covers:** AC-296.1, AC-296.3, AC-296.4, AC-296.5, AC-296.6, AC-296.9
**Goal:** `--defer` applies the person's recorded `approve` of exactly the current content, or writes back the kept proposal when the file holds its last accepted content. It refuses a rejected content without a question. Every other change is judged as today, and a person-only refusal asks the AC-296.1 question and keeps the proposal. `cplat spec test-diff` passes an applied file in any checkout.

**Implementation notes:**
- `defer()`: put cases 1 and 2 of design.md "test-diff --defer" before today's flow. Case 1 also comes before the `unchanged` shortcut, and so does case 2 when the file holds its last accepted content. The reject case reuses the put-back branch (#1566, #1759) and writes no `_refused` item.
- A person-only refusal: `_refused` gains `person_only`, `lines`, `question`, `blob` and `proposal` (from `testdiff_person`). Its `sha256` is `testdiff_person.content_sha(raw)`, also for a deleted file. Compute both before any put-back.
- `escalate_hint(f, why, reason, summary, sha256=None, ranges=None)`: when `testdiff_person.person_only(why)`, the question is `testdiff_person.question(...)`. The retag and assertion-line questions do not change. `refusal_fix` gets the text of design.md.
- `answers_about`: leave out bound answers whose sha256 is not the current content's (AC-296.4).
- `spec.py`: in `test_diff`, after the committed-corrections pass, `testdiff_person.passes(...)` for each refused file (design.md "test-diff (verdicts)"). The #983 `fix:` line gets the text of design.md. The first line and the exit code stay.
- `tests/cplat/test_testdiff_defer_retag.py` line 88 and `tests/cplat/test_1513_person_only_stops.py` (`test_…` around line 95) pin the old person-only question ("Only the person can approve", no `(suggested:`). Change them to the AC-296.1 text. Keep the 1513 checks that a system coordinator never takes it (`appship_sched.person_only` still matches the reason).
- `tests/cplat/test_testdiff_defer_person.py` (unit level, a git repo with a bare origin, the answer recorded with `answer_records.record`):
  - a person-only refusal prints the exact question with ranges and sha256 and keeps `blob` and `proposal`;
  - a recorded approve of that sha256 applies (exit 0, the exact line), and the approvals file and the `approved_test_diffs` item are written;
  - the file at its last accepted content gets the proposal written back and applied;
  - other content is judged as today, and a new sha256 asks a new question (AC-296.4);
  - a reject puts the file back and prints the rejection line with exit 1 and no refusal item;
  - an approve line the run committed itself (not in the ledger) and a resume answer are ignored (AC-296.6);
  - `test-diff` passes the applied file in a second clone that has the answer commit;
  - unattended `--approve` is still refused with the new `fix:` line (AC-296.9).

**Done when:** `cplat quiet test-fast -- tests/cplat/test_testdiff_defer_person.py tests/cplat/test_testdiff_defer_retag.py tests/cplat/test_1513_person_only_stops.py tests/cplat/test_239_defer.py tests/cplat/test_275_defer.py tests/cplat/test_1408_defer_answer.py tests/cplat/test_269_correct.py` passes, along with the acceptance tests for AC-296.1, AC-296.3 (the `--defer` part), AC-296.4, AC-296.5 (the `--defer` part) and AC-296.9.

## t3 — The spec need's person-only questions carry text, sha256 and lines; the kept proposal is found

**Files:** scripts/cplat/frozen_need.py, scripts/cplat/needs.py, tests/cplat/test_frozen_need.py, tests/cplat/test_needs_frozen.py
**Covers:** AC-296.2
**Goal:** `cplat needs` (also `--json`) shows one question per refused frozen file, with the AC-296.1 text, its `sha256` and `lines`, whatever the number of runs and units refusing the same content. `dispatch answer` can find the kept proposal.

**Implementation notes:**
- `frozen_need._KEYS` gains `person_only`, `lines`, `question` and `blob` (not `proposal`, so run rows stay small).
- `_questions`: a newest refusal with `person_only` gives the question of design.md "cplat needs" (`text` = the stored `question`, plus `lines`, `person_only: true` and `blob`). Others keep spec 275's text and gain `person_only: false` and `lines: null`. Keep the corrections-ledger drop (spec 269 asks the file).
- `find_proposal(repo, spec_id, file, sha256)`: read the spec's stored and buffered run records the way `runlist._collect` does (reuse its store reader and `runs._safe_buffer`; import inside the function). Return the first refusal `proposal` that decodes (`testdiff_person.decode`) to that sha256.
- `needs.render`: a person-only question prints `  question <file>: <text>` (+ ` (answered)`). Others print as today.
- Tests: two runs (a dispatch unit and a ship run) refusing the same file at the same sha256 → one question with both run ids and the exact text, `sha256` and `lines` in `--json`. A third refusal with a new sha256 replaces it. An old refusal without `person_only` keeps spec 275's text. `find_proposal` returns bytes from a buffered record and None for a wrong sha256.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_frozen_need.py tests/cplat/test_needs_frozen.py tests/cplat/test_275_needs.py tests/cplat/test_needs.py` passes, along with the acceptance tests for AC-296.2.

## t4 — dispatch answer settles a person-only question with the person's approve or reject

**Files:** scripts/cplat/dispatch_answer.py, tests/cplat/test_dispatch_answer_files.py
**Covers:** AC-296.3, AC-296.5, AC-296.6
**Goal:** the person answers a person-only question once, from their own session. `approve` writes the proposed content and a bound Changelog line in one recorded answer commit, so every later run applies it. `reject: <reason>` records a bound rejection. An unattended answer records nothing.

**Implementation notes:**
- `_answer_file`: when the question has `person_only: true`, run steps 1–5 of design.md "cplat dispatch answer" in order, before anything is written. Step 1 uses `corrections.person_present()` with the message `only the person approves a frozen-test change`. Step 2 uses `_parse_answer` (`REFUSED_ANSWER`).
- Approve: the bytes come from `frozen_need.find_proposal`, else `testdiff_person.proposal` with the question's `blob` in the checkout. Write with `testdiff_defer.write_back` (or `git rm` for `deleted`), and commit the spec folder and the file together (`spec_pr._git_ok(..., "commit", "-s", ...)`). This works for the local worktree and the remote transient clone (`after_commit=push` as today).
- Reject: write back `testdiff_defer.last_accepted(checkout, red, file)` only when the checkout's file has the question's sha256.
- Changelog line text: `TEXT + testdiff_person.suffix(file, lines, sha256)`. Ledger: `answer_records.record(..., lines=, verdict=, blob=)`. Follow-up: `runs.frozen_answer_followup(<newest run id in question["runs"]>, ...)`.
- Questions with `person_only: false` keep spec 275's path byte for byte.
- Tests (seams as in the existing file): approve from a person's session → the file holds the proposal, the bound line, the ledger entry with `lines`, `verdict` and `blob`, and the follow-up are written, and the item resumes. Reject → bound line, verdict reject, item resumes. `CPLAT_HEADLESS=1`, `CPLAT_UNIT` and `CPLAT_SYSTEM_DIR` each → exit 1 with the message and no commit, no ledger entry, no follow-up. `maybe` → exit 1 `answer 'approve' or 'reject: <reason>'` and nothing written. A remote unit pushes the commit with the file. A missing proposal → exit 1 with its message.

**Done when:** `cplat quiet test-fast -- tests/cplat/test_dispatch_answer_files.py tests/cplat/test_275_answer.py tests/cplat/test_269_dispatch.py tests/cplat/test_193_answer.py` passes, along with the acceptance tests for AC-296.3, AC-296.5 and AC-296.6.
