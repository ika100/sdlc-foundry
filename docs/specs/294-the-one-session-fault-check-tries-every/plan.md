---
spec_id: 294-the-one-session-fault-check-tries-every
shape: platform
spec_hash: 0b5e42b72a9b
summary: "The one-session fault check has no maximum: within 30 minutes per round it tries every possible fault, the reaching tests first and the whole fast suite for each fault still alive, with a hang limit that follows the suite; later rounds try earlier survivors first and take over unchanged catches; the reviewer gets every survivor grouped by line; today's check is unchanged"
tasks:
  - id: t1
    title: Fault keys, take-over rule and the order of a round
    files: [scripts/cplat/faultcarry.py, tests/cplat/test_faultcarry.py]
    covers: [AC-294.1, AC-294.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: The one-session run of the fault check (two stages, hang limit, no maximum, the new line)
    files: [scripts/cplat/faultcheck.py, scripts/cplat/mutation.py, tests/cplat/test_faultcheck.py, tests/cplat/test_mutation_one_session.py]
    covers: [AC-294.1, AC-294.2, AC-294.3, AC-294.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Reviewer gets every survivor sorted and grouped by line, with the not-observable rule
    files: [scripts/cplat/onesession_review.py, tests/cplat/test_onesession_review.py]
    covers: [AC-294.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: The driver passes the earlier round, stores the full fault record and drops the old constants
    files: [scripts/cplat/onesession_drive.py, scripts/cplat/onesession_state.py, tests/cplat/test_onesession_drive.py, tests/cplat/test_onesession_state.py]
    covers: [AC-294.1, AC-294.3, AC-294.4]
    parallel_safe: true
    depends_on: [t2, t3]
    done: true
  - id: t5
    title: ADR-181 sentence, reader pages, comparison page and changelog fragment
    files: [docs/adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md, docs/unattended-delivery.md, docs/FOUNDRY-VS-PLAIN.md, docs/changelog.d/294-one-session-fault-check-tries-every-fault.changed.md]
    covers: [AC-294.6]
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - "AC-294.6: after the build is merged, repeat the three one-session runs of \"safe edits\" from 2026-12-30 once (same task, hidden tests, 120 planted faults per run, same rule for noticeable faults; a run broken by its setup is replaced, a second attempt only with the maintainer's OK). Record in docs/FOUNDRY-VS-PLAIN.md, next to the 2026-12-30 values and also when a limit is missed: hidden tests passed (limit 80 of 80 each), faults caught by the three runs together without faults that change nothing (limit 97 %), median cost (limit USD 5.37), share of possible faults the first fault check of each run tried (limit 80 %), missed faults a caller can notice and how many of them the reviewer called not observable, minutes, rounds and models; add the journey rows to docs/PERFORMANCE.md"
---

# Plan — 294 The one-session fault check tries every fault it can

The contract is [design.md](design.md). Levels: t1, t3, t5 → t2 → t4. No plugin, prompt or template changes, so no plugin version bump and no rules-register entry. Every task signs off its commits (`git commit -s`). Unit tests sit beside the acceptance tests in `tests/cplat/`; `devbox`, `claude` and git commands of the copy are replaced through the seams (`mutation.run_suite`, `mutation.clock`, `mutation.prepare`, `CPLAT_CLAUDE`), never run for real.

The acceptance tests of the superseded AC-292.5 (`tests/cplat/test_292_fault.py`, the AC-292.5 block of `tests/cplat/test_292_drive.py`) are acceptance test files: the tester of this spec moves them to AC-294.1 (note 7). Coders do not edit them; the unit tests listed below are theirs to update.

## t1 — Fault keys, take-over rule and the order of a round

**Files:** scripts/cplat/faultcarry.py, tests/cplat/test_faultcarry.py
**Covers:** AC-294.1, AC-294.3
**Goal:** a pure module that names every fault by a key that survives moved lines, decides which earlier catches are taken over, and puts the faults of a round in the order design.md gives.

**Implementation notes:**
- Signatures of design.md "faultcarry"; imports `mutation` only for the `Mutant` type and `_is_test_file`.
- `key`: sha1 over file, kind, the node's source text (from `Mutant.start`/`end` on the file's text), the stripped line text and the occurrence index among equal prefixes in the file; first 16 hex digits.
- `keyed(root, found)`: records `{"key", "file", "line", "what", "source", "result": "untried", "by": None, "carried": False, "not_tried_again": False}` sorted by file, line, column; `source` is the stripped text of the fault's first line.
- `test_roots(globs)`: the literal path before the first wildcard segment, as a directory with a trailing `/`; `is_setup_file` as design.md.
- `plan`: take-over only with `by` set, neither `file` nor `by` in `changed`, `setup_changed` false; queue = earlier survivors still present, then the first fault of each uncovered file, then the rotation.

**Done when:** unit tests cover a moved line keeping its key, an edited line getting a new one, equal faults on two lines getting different keys, take-over refused for each of the four reasons (no `by`, source changed, catching test changed, setup file changed), earlier survivors first, and one fault per file in the first `f` places of a first round.

## t2 — The one-session run of the fault check (two stages, hang limit, no maximum, the new line)

**Files:** scripts/cplat/faultcheck.py, scripts/cplat/mutation.py, tests/cplat/test_faultcheck.py, tests/cplat/test_mutation_one_session.py
**Covers:** AC-294.1, AC-294.2, AC-294.3, AC-294.5
**Goal:** `mutation.mutate(..., all_tests=True, prior=…)` runs design.md "faultcheck.run" and returns its result; `one_session_line` prints the AC-294.1 lines; today's path behaves exactly as before.

**Implementation notes:**
- `mutation.py`: `SuiteRun` and the `run_suite` seam (parse the first `^(FAILED|ERROR) <path>::` line of the output for `failed`; read a plain `bool | None` from a replaced seam as `SuiteRun(value, None)`); `mutants(..., limit: int | None)` spreads only for an int; `mutate` and `mutate_copy` gain `prior=None`; with `all_tests` `mutate` returns `faultcheck.run(...)` (lazy import, no cycle at load).
- Remove `ONE_SESSION_MAX`; keep `ONE_SESSION_BUDGET = 1800` as the one constant; `--one-session` sets the budget and no maximum, `start()` omits `--max` then; text output with `--one-session` is the line plus `- <survivor>` lines.
- `one_session_line(result)` delegates to `faultcheck.line(result)`; the module docstring of `mutation.py` names the one-session path and spec 294.
- `faultcheck.run`: steps 1 to 5 of design.md; deadline = start of the baseline + budget; hang = `max(mutation.TIMEOUT, 2 × baseline seconds)`; a stage cut off before `hang` stops the round with that fault untried; restore the file and drop bytecode in a `finally`.
- `changed` = `git diff --name-only <prior.commit> HEAD` in the tree; a git error takes nothing over; `setup_changed` from `faultcarry.is_setup_file` over `changed` with the repo's test roots.
- `reaching_tests` as design.md, from `spec.repo_test_globs(root, shape)`.
- Result dict with every key of design.md, including today's `mutants`, `tested`, `killed`, `score`, `budget_hit` so `render` and `--json` keep working.
- Update `tests/cplat/test_mutation_one_session.py` to the new lines and the absent maximum; keep its test that the flag-less run uses the traced tests.

**Done when:** the AC-294.1, AC-294.2, AC-294.3 (take-over and survivors-first) and AC-294.5 acceptance tests pass, plus unit tests: stage 1 caught without stage 2; stage 1 green and stage 2 red caught with `by`; both green a survivor; a hang at the hang limit caught with `by: null`; a cut-off at the time limit untried; a 200 s baseline giving a 400 s hang limit; more than 20 faults all tried; `not tried again` for an earlier survivor not reached.

## t3 — Reviewer gets every survivor sorted and grouped by line, with the not-observable rule

**Files:** scripts/cplat/onesession_review.py, tests/cplat/test_onesession_review.py
**Covers:** AC-294.4
**Goal:** the reviewer's `## SURVIVORS` section and `verification.md` list every survivor in file and line order, grouped under the line's source text, each with its own id and what changed, and the prompt carries the `not observable` rule.

**Implementation notes:**
- `survivor_rows(survivors)` as design.md (stable sort by file and line, ids `F1…`, `fault` text `<file>:<line> <what>`); `Inputs.survivors` becomes a list of these dicts; `build_inputs` takes them as they are.
- `prompt`: the grouped section of design.md, `(not tried again)` after the kind where set, `none` when empty; no cap on the number.
- `RULES`: the survivor sentence of design.md replaces today's survivor bullet; the reply schema is unchanged.
- `render_verification(..., survivors: list[dict], ...)`: rows in the same order, `| F<n> <file>:<line> <what>[ (not tried again)] | verdict | reason |`.
- `review()` labels for `judge`: `F<n> <file>:<line> <what>`; `judge` itself is unchanged. Keep `survivor_pairs` only if another caller remains (t4 stops using it).
- Update `tests/cplat/test_onesession_review.py` to the dict survivors.

**Done when:** the AC-294.4 acceptance tests pass, plus unit tests: 40 survivors all in the prompt and in `verification.md` in the same order; two survivors of one line under one source line with two ids; the rule text present; a missing verdict for one of a line's survivors is still a finding.

## t4 — The driver passes the earlier round, stores the full fault record and drops the old constants

**Files:** scripts/cplat/onesession_drive.py, scripts/cplat/onesession_state.py, tests/cplat/test_onesession_drive.py, tests/cplat/test_onesession_state.py
**Covers:** AC-294.1, AC-294.3, AC-294.4
**Goal:** each round's fault check gets the earlier round's faults, its record keeps everything the next round and the reviewer need, and the line reaches `verification.md`, the PR, `wait` and the report unchanged in form.

**Implementation notes:**
- `_prior(repo, spec_id, sha)`: the newest `commits[<other sha>].fault` with a `faults` list (by `at`), as `{"commit", "faults"}`; `None` in a first round.
- `_fault`: `mutation.mutate_copy(repo, sp.id, base, limit=None, budget=mutation.ONE_SESSION_BUDGET, all_tests=True, prior=…)`; the error fallback dict gains `carried: 0, faults: []`; the record of design.md "Driver and records", survivors through `review_mod.survivor_rows`.
- `_run`: pass the survivor dicts to `build_inputs` and `render_verification`.
- `_record_run`: `fault` gains `carried`.
- `onesession_state.py`: remove `FAULT_MAX` and `FAULT_BUDGET` (note 6); nothing else reads them.
- Update `tests/cplat/test_onesession_drive.py` (the `fault` section now has `carried`) and `tests/cplat/test_onesession_state.py` (the constants test).

**Done when:** the AC-294.1, AC-294.3 and AC-294.4 acceptance tests that go through `one-session drive`/`wait` pass (no maximum passed, the earlier round's faults passed as `prior`, the `(<k> from an earlier round)` line in `verification.md`, every survivor to the reviewer), plus the updated unit tests and `devbox run test-fast`.

## t5 — ADR-181 sentence, reader pages, comparison page and changelog fragment

**Files:** docs/adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md, docs/unattended-delivery.md, docs/FOUNDRY-VS-PLAIN.md, docs/changelog.d/294-one-session-fault-check-tries-every-fault.changed.md
**Covers:** AC-294.6
**Goal:** every page that names the old limit says what the check does now, and the comparison page is ready for the repeated runs of AC-294.6.

**Implementation notes:**
- ADR-181: replace "at most 20 faults in 1,800 s" with "every possible fault within 1,800 s per round, the tests that import the changed module first and the whole fast suite for each fault still alive (spec 294)".
- `docs/unattended-delivery.md`, "Build in one session": a short paragraph "Fault check": no maximum, 30 minutes per round, the two lines of AC-294.1 with `(<k> from an earlier round)`, earlier survivors first, unchanged catches taken over, every survivor goes to the reviewer and a doubtful one is a `gap`.
- `docs/FOUNDRY-VS-PLAIN.md`: "tries up to 20 small faults" becomes the new behaviour; in "What the missed limit means" and in rows I3/S1 one sentence that spec 294 lifts the maximum and that the repeated "safe edits" runs are pending (no invented numbers).
- Fragment per `docs/changelog.d/README.md`, in the style of `292-one-session-build.added.md`: a bold summary ending `(spec 294).`, then the new line, the time limit per round, the take-over and the reviewer rule; links relative to `docs/changelog.d/`; no `Caused by:` line (a `changed` fragment).

**Done when:** `devbox run quality` passes (links and docs check); AC-294.6 is closed by the human step after the build.
