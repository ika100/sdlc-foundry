---
spec_id: 240-the-pre-freeze-check-runs-the-repo-rules
shape: platform
spec_hash: 4f20a54ff075
summary: build tests --red runs the four test-file rules over the acceptance tests the build changed, the reviewed commit refuses while one remains, and the tester's run entry counts each finding
tasks:
  - id: t1
    title: Pre-freeze rules check (red_rules) in build tests --red and the freeze gate
    files: [scripts/cplat/red_rules.py, scripts/cplat/promptpins.py, scripts/cplat/changelogpins.py, scripts/cplat/buildtests.py, scripts/cplat/testreview.py]
    covers: [AC-240.1, AC-240.2, AC-240.3, AC-240.4, AC-240.5, AC-240.7, AC-240.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Tester events with reason rules finding (--rules-finding) and their report label
    files: [scripts/cplat/runs_agents.py, scripts/cplat/runs_report.py]
    covers: [AC-240.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Build Phase 1 sends rules lines with the red lines and records them
    files: [plugins/component/commands/build.md, docs/rules/plugins/component/commands/build.yml]
    covers: [AC-240.3, AC-240.4, AC-240.6]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: ADR, component plugin version and changelog fragment
    files: [docs/adr/, docs/adr/README.md, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/1301-pre-freeze-rules-check.added.md]
    covers: [AC-240.1]
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - Only if `cplat platform rules check` reports prompt growth that t3 could not offset - run the eval-gate benchmarks and `cplat platform rules rebaseline --reason "<why>"`
---

# Plan — 240 The pre-freeze check runs the repo rules check over new acceptance tests

The contract is [design.md](design.md). Level 0 runs t1 (the check and the gate), t2 (the run record) and t4
(bookkeeping) with disjoint files. Level 1 is t3, the prompt: it names the `rules:` lines of t1 and the
`--rules-finding` flag of t2, and its covered criteria's tests exercise both.

AC-240.1 is on t4 only as the ADR that records the decision.

## t1 — Pre-freeze rules check (red_rules) in build tests --red and the freeze gate

**Files:** scripts/cplat/red_rules.py, scripts/cplat/promptpins.py, scripts/cplat/changelogpins.py,
scripts/cplat/buildtests.py, scripts/cplat/testreview.py
**Covers:** AC-240.1, AC-240.2, AC-240.3, AC-240.4, AC-240.5, AC-240.7, AC-240.8
**Goal:** in a `platform` repo, `cplat component build tests <id> --red` prints one `rules: <rule> <file>:<line>: <fix>`
line per finding of the four test-file rules in the test files the build changed since its base, plus an
`on escalation:` line naming them, and `cplat component build reviewed` refuses while one remains (design Contract 1–4).
Every other shape is untouched.

**Implementation notes:**
- `promptpins.scan(root, files=None)` and `changelogpins.scan(root, files=None)`: with `files`, iterate those
  repo-relative paths (sorted, existing, under `tests/`, `.py`) instead of `tests.rglob("*.py")`; nothing else changes,
  so `rulescheck.check` (which passes no files) and its output stay identical.
- New `red_rules.py` per Contract 1: `RULES`, `FIXES` (reuse `promptpins.PIN_MESSAGE` and `changelogpins.MESSAGE`
  verbatim; the two new fix texts exactly as written there), `Finding.text()/name()`, `base`, `changed_tests`,
  `findings`, `escalation_line`.
- `base`: `git merge-base main HEAD`, else `origin/main`; `None` when neither works (as `testreview._range` does).
  `changed_tests`: `git diff --no-renames --diff-filter=AM --name-only <base> HEAD`, kept when under `tests/` and ending
  `.py`; `[]` without a base.
- `findings` returns `[]` unless `spec.repo_shape(root) == "platform"`; it never calls `rulescheck.check` (no register,
  prompt, byte or link work) and starts no process but `git` (AC-240.5).
- `buildtests.build_tests(..., red=True)`: set `doc["rules"]` (the `text()` lines) and `doc["rules_escalation"]`
  in every shape (empty / `None` outside `platform`), before the pytest branch, so a repo whose trace is empty still
  gets them. `main` prints imports lines, rules lines, the escalation line, then the command line last.
- `testreview._red_gate`: after the `imports` refusal and before `if not doc["command"]`, refuse with the message and
  hint of Contract 4 when `doc["rules"]` is non-empty.
- Update the docstrings of `buildtests` and `red_rules` (usage lines); keep `rulescheck`'s docstring true (`--only`
  unchanged).

**Done when:** the acceptance tests of AC-240.1, AC-240.2, AC-240.3, AC-240.4, AC-240.5, AC-240.7 and AC-240.8 that
exercise `red_rules`, `build tests --red` and `build reviewed` pass, and `test_168_*`, `test_180_*`, `test_205_*`,
`test_179_test_review.py`, `test_230_*`, `test_234_red_guard.py` and the `cplat platform rules check` tests still pass.

## t2 — Tester events with reason rules finding (--rules-finding) and their report label

**Files:** scripts/cplat/runs_agents.py, scripts/cplat/runs_report.py
**Covers:** AC-240.6
**Goal:** `cplat platform runs agent tester --rules-finding '<rule> <file>:<line>'` records one tester event per value
with reason `rules finding`, the rule and the file, and `cplat platform runs report --agents` counts it in the tester's
events and can list `rules finding <rule>` among the top causes (design Contract 5).

**Implementation notes:**
- `runs_agents.TESTER_REASONS` gains `"rules finding"`. `tester(..., rules_findings: Sequence[str] = ())`: parse each
  value as `<rule> <file>:<line>` (rule in the four names of Contract 1; split the file at the last `:`, line an int);
  event `{"reason": "rules finding", "rule", "file", "line", "criterion": None, "test": None}`. A malformed value → `_problem`
  (`malformed: rules finding '<value>'`), the others are still recorded.
- Keep the four rule names as a literal tuple here (or import `red_rules.RULES` lazily inside the function) so this task
  does not depend on t1 at import time.
- Parser: `s.add_argument("--rules-finding", action="append", default=[])`; `_dispatch` passes it.
- `runs_report._labels`: a `tester` event with reason `rules finding` → `rules finding <rule>`. Leave
  `runs_report.TESTER_REASONS` and `by_reason` unchanged (the frozen AC-089.11 test pins that map).

**Done when:** the AC-240.6 tests pass, and `test_runs_agents.py`, `test_runs_report_agents.py` and `test_165_test_problems.py`
still pass.

## t3 — Build Phase 1 sends rules lines with the red lines and records them

**Files:** plugins/component/commands/build.md, docs/rules/plugins/component/commands/build.yml
**Covers:** AC-240.3, AC-240.4, AC-240.6
**Goal:** build Phase 1 passes every `rules:` line of `cplat component build tests <id> --red` to the tester in the same
round as the red-check lines, within the same 2 rounds, escalates leftovers with cause `code` through the
`on escalation:` text, and records each line sent in its one tester metrics call (design Contract 6).

**Implementation notes:**
- The red-check bullet (Phase 1, "After each tester round …"): add `rules:` to the lines that go back
  ("Each other `test error`, `passes`, `must pass` or `rules:` line goes back") and let the tester message cover them
  (fix the rule's finding as its line says). The existing "lines left after 2 rounds (the `on escalation:` text) →
  escalate `--cause code`" already covers rules lines; do not add a second escalation sentence.
- The metrics bullet: `cplat platform runs agent tester [--untraced <AC>]... [--wrong-failure <test>]...
  [--rules-finding '<rule> <file>:<line>']...`.
- Keep every string the existing build.md tests pin (`TEST FINDINGS`, `UNRESOLVED:`, `--unresolved`, `git revert`,
  `resolve test-review findings for`, `on escalation:`, `--cause code`, `regression of built criteria`).
- **Bytes:** the prompt total must not grow (docs/rules/README.md); pay for the words by tightening the two bullets.
  Do not rebaseline in this build.
- Register: update the `text` of each entry whose sentence changed; a new rule sentence gets a `practice` entry with
  its reason clause and `source: spec 240`. No new hard rule.

**Done when:** `cplat platform rules check` passes, the AC-240.3, AC-240.4 and AC-240.6 prompt tests pass, and the
build.md tests of specs 179, 205, 230 and 234 still pass.

## t4 — ADR, component plugin version and changelog fragment

**Files:** docs/adr/, docs/adr/README.md, plugins/component/.claude-plugin/plugin.json,
.claude-plugin/marketplace.json, docs/changelog.d/1301-pre-freeze-rules-check.added.md
**Covers:** AC-240.1 (recorded decision; see the introduction)
**Goal:** the decision is an ADR, the component plugin carries a new minor version in both places, and the changelog
names the change.

**Implementation notes:**
- `cplat adr add repo-rules-judge-acceptance-tests-before-freeze --decision "In the platform repo, the four test-file
  rules of cplat platform rules check judge the acceptance tests a build changed before they freeze, and the reviewed
  commit refuses while one finding remains"`; fill in Status (Accepted, spec 240), Context (2026-W49 retro #1280:
  stray marks and a changelog glob froze and broke 6–7 meta-tests after merge), Decision (design Decisions and
  Contract 3–4), Consequences (findings share the red check's 2 rounds; a pin a later task creates is still only
  caught after merge; other shapes unaffected). Builds on ADR-121 and ADR-103.
- Minor bump of `component`: 1.32.1 → 1.33.0 in `plugin.json` and `marketplace.json`; if `main` moved, bump the minor
  of whatever is current.
- Fragment per `docs/changelog.d/README.md`, ending its bold summary in `(#1301).`.

**Done when:** `devbox run validate` passes and `cplat platform pr-check` reports no version or fragment finding.
