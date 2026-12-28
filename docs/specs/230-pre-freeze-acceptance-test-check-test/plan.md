---
spec_id: 230-pre-freeze-acceptance-test-check-test
shape: platform
spec_hash: 76d527ed53ef
summary: The pre-freeze test review checks each acceptance test against the whole design and the other tests and records findings by kind; test-diff accepts added Python tests in a frozen file without a record
tasks:
  - id: t1
    title: build reviewed records finding kinds (--finding, KINDS, findings line)
    files: [scripts/cplat/testreview.py]
    covers: [AC-230.3, AC-230.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Reviewer test-review mode checks the whole design and the other tests; build Phase 1 passes the design and the kinds
    files: [plugins/svc/agents/reviewer.md, docs/rules/plugins/svc/agents/reviewer.yml, plugins/component/commands/build.md, docs/rules/plugins/component/commands/build.yml]
    covers: [AC-230.1, AC-230.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: test-diff accepts added tests in a frozen Python file and a new test file in the fallback selection
    files: [scripts/cplat/testdiff_added.py, scripts/cplat/spec.py]
    covers: [AC-230.4, AC-230.5, AC-230.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Seeded test-review fixture, reply scorer and the test-review benchmark workflow
    files: [scripts/cplat/testreview_eval.py, scripts/cplat/benchmark/seeds/test-review.json, scripts/cplat/runs_bench.py, scripts/cplat/benchmark/tasks.json, scripts/cplat/benchmark/README.md, scripts/cplat/evalgate.py]
    covers: [AC-230.2]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: ADRs, plugin versions and changelog fragment
    files: [docs/adr/, docs/adr/README.md, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/1046-test-review-kinds-added-tests.changed.md]
    covers: [AC-230.1, AC-230.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: test-diff accepts added test(...) and it(...) calls in a frozen TypeScript or JavaScript file (#1694)
    files: [scripts/cplat/testdiff_added.py, tests/cplat/test_230_added_tests_ts.py]
    covers: [AC-230.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
human_steps:
  - Trust the benchmark folder once (cd <state dir>/benchmark/test-review && claude, accept the dialog, /exit), then run `cplat platform runs benchmark test-review --plugins plugins` before the release; it proves AC-230.2 with the real reviewer
  - Only if `cplat platform rules check` reports prompt growth that t2 could not offset - run the eval-gate benchmarks and `cplat platform rules rebaseline --reason "<why>"`
---

# Plan — 230 Pre-freeze acceptance-test check; test-diff approves added tests

The contract is [design.md](design.md). Level 0 runs t1 (the reviewed command), t2 (the prompts), t3 (test-diff) and
t5 (bookkeeping) with disjoint files. Level 1 is t4, whose scorer imports `testreview.KINDS` from t1.

AC-230.1 is on t1 because `KINDS` is its single definition and on t5 only as the ADR that records it; AC-230.4 on t5
likewise (the second ADR). AC-179.5 is already superseded in spec 179; its tests in `tests/cplat/test_179_test_review.py`
stay and must keep passing (they pin the `--findings` form and some reviewer words, see t1 and t2).

## t1 — build reviewed records finding kinds (--finding, KINDS, findings line)

**Files:** scripts/cplat/testreview.py
**Covers:** AC-230.3, AC-230.1
**Goal:** `cplat component build reviewed <id> --finding '<kind>'...` writes `findings: <n> (<kind> <count>, …)` into
the reviewed commit; an unknown kind exits 1 naming the allowed kinds with no commit; `--findings <n>` alone works as
before (design Contract 2).

**Implementation notes:**
- Add `KINDS` (exact order of design Contract 1) and `findings_line(n, kinds)`: without kinds `findings: <n>`; with
  kinds, n = `len(kinds)`, then ` (` + `<kind> <count>` for each kind with a count, in `KINDS` order, `, `-joined + `)`.
- `commit(..., kinds=None)`: use `findings_line` for the first body line; keep the positional signature.
- `main`: `--finding` with `action="append"`, default `[]`. Validate right after `parse_args`, before the "already
  reviewed" check and before any git call: unknown kind → `PlatformError` with the exact message of Contract 2 (the
  kinds must be in the message itself, not only the hint); `--findings` explicitly given and not equal to the number
  of `--finding` values → the mismatch error. Detect "explicitly given" with `default=None`.
- The stdout line uses n (the count of `--finding` values when given). Update the module docstring's usage line.
- Keep `REVIEWED_MSG`, `reviewed_commit`, `unresolved`, `_parse` and the red gate unchanged.

**Done when:** the AC-230.3 tests pass and `tests/cplat/test_179_test_review.py` still passes.

## t2 — Reviewer test-review mode checks the whole design and the other tests; build Phase 1 passes the design and the kinds

**Files:** plugins/svc/agents/reviewer.md, docs/rules/plugins/svc/agents/reviewer.yml,
plugins/component/commands/build.md, docs/rules/plugins/component/commands/build.yml
**Covers:** AC-230.1, AC-230.3
**Goal:** the reviewer compares each traced test with its criterion, every section of `design.md` and every other
traced test, and replies one line per finding with one of the five kinds (design Contract 1); build Phase 1 gives it
the whole design and turns its findings into `--finding` flags.

**Implementation notes:**
- reviewer.md, `**Test-review mode.**` paragraph: inputs `Criteria`, `Design` (whole `design.md`, or `none`), `TRACE`;
  read all traced tests together; the five kinds with a few words each; reply format of Contract 1 including ` + ` for
  a pair. Keep the words `fixture`, `does not define`, `cannot produce`, `TEST FINDINGS: ` and `write nothing`
  (pinned by `test_179_test_review.py`).
- build.md Phase 1, reviewer bullet (line 41): `Design` (the whole `design.md`, verbatim) instead of `Contract`; keep
  `model: "sonnet"`. Reviewed bullet (line 42): `cplat component build reviewed <id> [--finding '<kind>']...
  [--unresolved '<test> | <AC> | <kind>: <what>']...`, one `--finding` per `TEST FINDINGS` line; no finding → no tester
  round, straight to lint-fix and the reviewed commit. Keep the order trace → test-review mode → build reviewed and
  the strings `TEST FINDINGS`, `UNRESOLVED:`, `--unresolved`, `git revert`, `resolve test-review findings for`.
- The tester's `Contract` input (line 34) stays as it is.
- **Bytes:** the four prompt and register files must not grow the prompt total (docs/rules/README.md); pay for the new
  words by tightening the two bullets and the paragraph they extend. Do not rebaseline in this build.
- Register: update the `text` of an entry whose sentence changed; a new rule sentence gets a `practice` entry with its
  reason clause and `source: spec 230`. No new hard rule.

**Done when:** `cplat platform rules check` passes, the AC-230.1/AC-230.3 prompt-structure tests pass, and the prompt
tests of `tests/cplat/test_179_test_review.py` still pass.

## t3 — test-diff accepts added tests in a frozen Python file and a new test file in the fallback selection

**Files:** scripts/cplat/testdiff_added.py, scripts/cplat/spec.py
**Covers:** AC-230.4, AC-230.5, AC-230.6
**Goal:** `cplat spec test-diff` passes a frozen Python file that only gains new criterion-tagged tests (with new
helpers and non-autouse fixtures) as `added tests only: …`, combined with spec 205's neutral changes, and a new test
file in the fallback selection as `added test file: …`; every other case keeps its old first reason (design Contract 3).

**Implementation notes:**
- New `testdiff_added.py` with `judge` and `judge_new` exactly as Contract 3 (rules 1–6, 3a). Use `ast` with
  `end_lineno`; compare comments with `testdiff_neutral._py_parts` rather than a second tokenizer. `spec` is imported
  inside functions (it imports this module lazily).
- "Refers to" set and duplicate check per the Decisions bullet; a name defined anywhere in `old` (any depth) counts.
- Test names in source order: module function `name`, method `Class::name`.
- `spec.test_diff`: compute `active = {id for s in judged_specs(root) for id in s.active_acs()}` once; remember
  `fallback = frozen is None and not <files as passed>`.
- In the loop, a file missing at the base and present now: when `fallback` and `judge_new` returns a verdict →
  `(True, verdict)`; else today's `new or deleted file`.
- A file present at both ends, after `suppression_only`: order of Contract 3 (neutral → formatting pass → added →
  formatting refusal). Approvals, helper and type-only rewrites stay below, unchanged; they only touch refused files.
- Do not touch `tighten_test_change`, `approve_test_change` or `runs_agents.refused_test_diff`: nothing is recorded.
- The `spec.main` print line already prints `<file>: <why>` for a passing file; no change there.

**Done when:** the AC-230.4 to AC-230.6 tests pass, and `test_205_no_assertion_changed.py`, `test_160_lint_suppressions.py`,
`test_179_*`, `test_171_*`, `test_172_*` and `test_spec*.py` still pass.

## t4 — Seeded test-review fixture, reply scorer and the test-review benchmark workflow

**Files:** scripts/cplat/testreview_eval.py, scripts/cplat/benchmark/seeds/test-review.json,
scripts/cplat/runs_bench.py, scripts/cplat/benchmark/tasks.json, scripts/cplat/benchmark/README.md,
scripts/cplat/evalgate.py
**Covers:** AC-230.2
**Goal:** a seeded fixture with exactly one contradiction of each kind plus two consistent tests, a scorer that
judges a reviewer reply against it, and `cplat platform runs benchmark test-review` that runs the real reviewer on the
fixture and records the scorer's verdict (design Contract 4).

**Implementation notes:**
- Seed JSON per Contract 4: the spec 903 files and the eight tests of the fixture table, distinct inputs per test.
  The tests call a `greet` CLI through `subprocess`; they need not run (the reviewer only reads them).
- `testreview_eval.py`: `parse`, `score`, `judge` as Contract 4; import `KINDS` from `testreview`.
- runs_bench: add `test-review` to the workflow choices and `EXPECTED` (`"findings"`); a task with `fixture` skips
  `sample_of`, `_remote_main`, `reset_sample` and `snapshot`'s GitHub calls, builds its folder with a new
  `prepare_fixture(seed, clone)` (git init once, `clear_runs`, remove every file but `.git`, write `files`, commit with
  `GIT_IDENTITY`), keeps the trust check, and records the run with `repo="local/test-review"`.
- `result()` for `findings`: read `<clone>/test-review-reply.txt` → `testreview_eval.judge(text, seed["expected"])`.
- tasks.json entry per Contract 4; README gets a `## test-review` section (what it runs, trust once, opt-in gate).
- evalgate: `REVIEW_STEP` for `plugins/svc/agents/reviewer.md`; `selected(changed, ux, workflows, review=())` appends
  `test-review` when `review` is non-empty; `check` passes it. Existing callers and tests keep working unchanged.

**Done when:** the AC-230.2 tests (fixture shape, scorer on correct and faulty replies, the benchmark's result
judgement) pass, and `test_151_eval_gate.py`, `test_222_ux_measured.py`, `test_188_explore_stop.py`,
`test_bench_arms.py`, `test_108_benchmark.py` and `test_runs_bench_plugins.py` still pass.

## t5 — ADRs, plugin versions and changelog fragment

**Files:** docs/adr/, docs/adr/README.md, plugins/component/.claude-plugin/plugin.json,
plugins/svc/.claude-plugin/plugin.json, .claude-plugin/marketplace.json,
docs/changelog.d/1046-test-review-kinds-added-tests.changed.md
**Covers:** AC-230.1, AC-230.4 (recorded decisions; see the introduction)
**Goal:** both decisions are ADRs, the changed plugins carry new minor versions in both places, and the changelog
names the change.

**Implementation notes:**
- `cplat adr add test-review-checks-the-whole-design-and-test-pairs --decision "The pre-freeze test review checks each
  acceptance test against its criterion, the whole design and the other tests, and records every finding with one of
  five kinds"`; fill in Status (Accepted, spec 230), Context (W47: 42 stops, contradictions with design decisions and
  between tests), Decision (Contract 1 and 2), Consequences (retro can count kinds; still one round, AC-179.6).
  Builds on ADR-101.
- `cplat adr add frozen-python-tests-may-gain-new-tests --decision "cplat spec test-diff accepts, without a record, a
  frozen Python test file that only gains new criterion-tagged tests and new non-autouse helpers"`; Context (0.81
  refused test diffs per run), Decision (Contract 3, subtraction), Consequences (Python only; other languages keep
  `--tighten`). Builds on ADR-121.
- Minor bumps: component 1.30.1 → 1.31.0, svc 4.16.3 → 4.17.0, in `plugin.json` and `marketplace.json`; if `main`
  moved, bump the minor of whatever is current.
- Fragment per `docs/changelog.d/README.md`, ending its bold summary in `(#1046).`.

**Done when:** `devbox run validate` passes and `cplat platform pr-check` reports no version or fragment finding.
