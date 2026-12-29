---
spec_id: 292-one-session-builds-a-single-repo-change
shape: platform
spec_hash: 22c55bdf9748
summary: "Opt-in `--one-session` for /component:build and /component:ship: the command session builds code, tests and docs; `cplat component build one-session submit|wait` runs the checks, a 30-minute fault check, the change list and a fresh read-only reviewer as code, with one 3-round limit; ship stops at the open PR; every run record holds build_path and one-session runs never count for the eval gate or as full"
tasks:
  - id: t1
    title: One-session state, refusals, git marker, rounds and tree key
    files: [scripts/cplat/onesession_state.py, tests/cplat/test_onesession_state.py]
    covers: [AC-292.3, AC-292.8, AC-292.10, AC-292.11, AC-292.12]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: List changed, removed or skipped tests and loosened checks from the diff
    files: [scripts/cplat/onesession_changes.py, tests/cplat/test_onesession_changes.py]
    covers: [AC-292.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Fault check of the one-session path in cplat spec mutate
    files: [scripts/cplat/mutation.py, tests/cplat/test_mutation_one_session.py]
    covers: [AC-292.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Read-only reviewer process, verdict judging and verification.md
    files: [scripts/cplat/onesession_review.py, tests/cplat/test_onesession_review.py]
    covers: [AC-292.6, AC-292.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Run the shape's checks on one commit and record each result
    files: [scripts/cplat/onesession_checks.py, tests/cplat/test_onesession_checks.py]
    covers: [AC-292.4]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: cplat component build one-session start, status and end
    files: [scripts/cplat/onesession.py, scripts/cplat/buildcmd.py, tests/cplat/test_onesession_start.py]
    covers: [AC-292.1, AC-292.3, AC-292.9, AC-292.10]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t7
    title: build_path on run records, the continues line of runs begin, the per-path report
    files: [scripts/cplat/runs.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_build_path.py]
    covers: [AC-292.10, AC-292.12]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t8
    title: Ship with --one-session (start, pr, land, Stop hook, report, detach)
    files: [scripts/cplat/ship.py, scripts/cplat/ship_handoff.py, scripts/cplat/ship_report.py, tests/cplat/test_ship_one_session.py]
    covers: [AC-292.1, AC-292.2, AC-292.3, AC-292.8, AC-292.10, AC-292.11]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t9
    title: PR texts, cplat pr open refusal, eval gate and benchmark exclusion
    files: [scripts/cplat/runs_built.py, scripts/cplat/pr_summary.py, scripts/cplat/pr_open.py, scripts/cplat/evalgate.py, scripts/cplat/runs_bench.py, tests/cplat/test_pr_one_session.py]
    covers: [AC-292.5, AC-292.7, AC-292.12]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t10
    title: submit, the detached drive and wait
    files: [scripts/cplat/onesession_drive.py, tests/cplat/test_onesession_drive.py]
    covers: [AC-292.4, AC-292.5, AC-292.6, AC-292.7, AC-292.8, AC-292.9, AC-292.10]
    parallel_safe: true
    depends_on: [t1, t2, t3, t4, t5]
    done: true
  - id: t11
    title: Headless without units or Agent tool, cplat next, test-diff refusal
    files: [scripts/cplat/headless.py, scripts/cplat/nextstate.py, scripts/cplat/spec.py, tests/cplat/test_headless_one_session.py]
    covers: [AC-292.1, AC-292.2, AC-292.9, AC-292.10]
    parallel_safe: true
    depends_on: [t1, t6]
    done: true
  - id: t12
    title: build.md and ship.md hand over to the one-session path
    files: [plugins/component/commands/build.md, plugins/component/commands/ship.md, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/commands/ship.yml, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json]
    covers: [AC-292.1, AC-292.2, AC-292.11]
    parallel_safe: true
    depends_on: [t6, t8, t10]
    done: true
  - id: t13
    title: Reader docs, orchestration model and changelog fragment
    files: [docs/AGENTS.md, docs/unattended-delivery.md, docs/run-records.md, site/src/content/docs/concepts/delivery-flow.md, docs/changelog.d/292-one-session-build.added.md]
    covers: []
    parallel_safe: true
    depends_on: [t6, t7, t8, t10]
    done: true
---

# Plan — 292 One session builds a single-repo change, as an option

The contract is in [design.md](design.md); the decision in ADR-181. Levels: t1, t2, t3, t4 → t5, t6, t7, t8, t9 → t10, t11 → t12, t13.

Every task signs off its commits (`git commit -s`, platform repo). Tests are unit tests next to the acceptance tests in `tests/cplat/`; `claude`, `devbox` and `gh` are replaced in them (`CPLAT_CLAUDE`, the modules' `run`/`run_tests` hooks), never called.

## t1 — One-session state, refusals, git marker, rounds and tree key

**Files:** scripts/cplat/onesession_state.py, tests/cplat/test_onesession_state.py
**Covers:** AC-292.3, AC-292.8, AC-292.10, AC-292.11, AC-292.12
**Goal:** the one module every other part asks whether a spec is on the one-session path, may start on it, how many rounds it used and whether its review is current.

**Implementation notes:**
- Constants and the signatures of design.md "Constants and helpers"; stdlib plus `spec`, `core`, `ci_reuse.is_doc`.
- `refusal` returns the reasons of the start table in that order and reads only (no git write, no state write); the acceptance-tests check looks for the subject `acceptance tests for <id>` on HEAD and on `feature/<id>` when that branch exists.
- `is_one_session`: `git log --format=%B --grep "Build-path: one-session"` on HEAD and on `feature/<id>`, matching the trailer and the spec id in the subject.
- State file `<git dir>/cplat-one-session.json` (`git rev-parse --git-dir`, per worktree): `load`, `save` (atomic), the per-commit cache of design.md `status --json` `last`, the drive record, outcome, stop.
- `rounds`: state, else the highest `One-session-round:` trailer on the branch; `add_round` returns False once `ROUND_CAP` rounds are used and records the stop cause.
- `tree_key`: sha256 over `git ls-tree -r <rev>` paths and blob ids, leaving out `ci_reuse.is_doc` paths.
- `review_current`, `unfinished_line` (the AC-292.9 text with `n of m` and the ids), `is_one_session_record`, `pr_body` exactly as design.md says.

**Done when:** the acceptance tests of the covered criteria that exercise refusal reasons, path detection and rounds pass, plus the unit tests of this module.

## t2 — List changed, removed or skipped tests and loosened checks from the diff

**Files:** scripts/cplat/onesession_changes.py, tests/cplat/test_onesession_changes.py
**Covers:** AC-292.7
**Goal:** `collect(repo, base, rev)` returns every item of the design.md "Change list" table, nothing for added tests.

**Implementation notes:**
- Test files from `spec.repo_test_globs(repo, shape)`; per Python test file compare the `test_*` functions and methods of `base` and `rev` with `ast` (removed, changed after stripping docstrings and comments, gained a skip/xfail decorator or call). Neutral changes reuse `testdiff_neutral.judge` so formatting alone lists nothing.
- Config files: parse the added and removed lines of `git diff -U0 base..rev` for the listed files; compare numeric coverage limits old against new.
- Suppression comments: added lines of any changed `.py` file.
- Ids `C1…` in file and line order; the function is pure apart from `git show`/`git diff`.

**Done when:** the AC-292.7 acceptance tests about the list pass, plus unit tests for each kind and for "new test is not listed".

## t3 — Fault check of the one-session path in cplat spec mutate

**Files:** scripts/cplat/mutation.py, tests/cplat/test_mutation_one_session.py
**Covers:** AC-292.5
**Goal:** `--one-session` (and `all_tests=True` in `mutate`/`mutate_copy`) tries up to 20 faults in 1,800 s with the whole fast suite and yields `selected`, `tried`, `caught`, survivors and the AC-292.5 line.

**Implementation notes:**
- `run_tests(root, [], timeout)` with an empty file list runs `devbox run test-fast -- -x -q -p no:cacheprovider`; the baseline needs no traced test on this path.
- `one_session_line(result) -> str` returns exactly one of the three lines of design.md; a setup error is `incomplete` with `0 of <selected>`; no mutant found is `skipped`.
- Defaults without the flag stay 90 s, `MAX_MUTANTS`, traced tests (AC-292.2: today's check is unchanged).
- Add the flag to `add_parser` and `main`; `--start` passes it to the detached `--copy` run.

**Done when:** the AC-292.5 acceptance tests pass, plus unit tests with a replaced `run_tests` and `clock` for complete, budget-cut and skipped runs.

## t4 — Read-only reviewer process, verdict judging and verification.md

**Files:** scripts/cplat/onesession_review.py, tests/cplat/test_onesession_review.py
**Covers:** AC-292.6, AC-292.7
**Goal:** `review(repo, sp, inputs) -> Review` starts one fresh reviewer, parses and judges its reply; `render_verification(...)` writes the design.md format.

**Implementation notes:**
- Prompt built only from the inputs (spec text, diff with the 200,000-byte cap, checks, survivors `F<n>`, change items `C<n>`) and the rules and schema of design.md "Review"; no commit messages.
- Command: `CPLAT_CLAUDE` or `claude`, `-p`, `--output-format stream-json --verbose`, `--model` from the front matter of `plugins/svc/agents/reviewer.md`, `--tools Read,Glob,Grep`, `--max-turns 80`, timeout 1,800 s, environment without `CPLAT_UNIT`; parse the last `result` line (as `dispatch_agent._result_of`) and its last JSON object.
- `judge(verdicts, active_ids, survivor_ids, change_ids) -> (passed, findings)` with the finding lines of design.md, missing entries included.
- `Review` carries tokens and cost for the run record; a failed or unparsable call raises `ReviewFailed(why)` (the driver retries once).
- `render_verification` writes `**Result:**`, the build-path line, the four sections, with the fault-check line passed in verbatim.

**Done when:** the AC-292.6 and the judging part of AC-292.7 acceptance tests pass, plus unit tests with a fake `claude` script (tools flag, no Write/Edit/Bash, missing verdicts refused).

## t5 — Run the shape's checks on one commit and record each result

**Files:** scripts/cplat/onesession_checks.py, tests/cplat/test_onesession_checks.py
**Covers:** AC-292.4
**Goal:** `run(repo, sp, sha) -> list[CheckResult]` runs the check list of design.md "drive" step 1 for the repo's shape, records each result in the state under `sha` and skips a check that already has one.

**Implementation notes:**
- Recipes through `devbox run <recipe>` with output to a log as `quiet` does (reuse `quiet._log_path` and `failsum` for the summary line); `image-build` only for a deployable shape (`shapecmd.route`).
- `trace`: `spec.trace` over `repo_test_globs`; red names the untested ids.
- Before and after each check compare HEAD and `git status --porcelain`; a change raises `TreeChanged`.
- Results carry `name`, `result`, `summary`, `log`; a red `security` adds the `cplat deps patch` hint to its finding.

**Done when:** the AC-292.4 acceptance tests about which checks run and their order pass, plus unit tests with a replaced runner (per shape, cache hit, tree change).

## t6 — cplat component build one-session start, status and end

**Files:** scripts/cplat/onesession.py, scripts/cplat/buildcmd.py, tests/cplat/test_onesession_start.py
**Covers:** AC-292.1, AC-292.3, AC-292.9, AC-292.10
**Goal:** the CLI of design.md "Commands" for `start`, `status` and `end`; `buildcmd.main` routes `one-session` to `onesession.main`, which imports `onesession_drive` lazily for `submit`, `wait` and `drive`.

**Implementation notes:**
- `start`: refusal first (prints the two lines, exit 1, nothing changed); fresh start: branch, `set-status building`, signed commit with the trailer, state, `runs.set_section(rid, "build_path", "one-session")`; resume prints `continues: one-session build`, rounds, last commit outcome and open findings.
- The brief: criteria in full, non-goals, `design.md` contract when present, the rules with reasons of design.md, the `next:` line; `--ship` changes the PR line and the today's-path command.
- `--budget` opens the run budget as `ship start` does (`budget.parse_options`); without it today's defaults for a run without a plan apply.
- `status [--json]` as design.md; `end` as design.md (exit 0 or 4), recording the stop on the run (`escalated`) and in the state.
- Branch switch and commits through `core.run(["git", …])` with `core.git_identity`; never `git stash`.

**Done when:** the acceptance tests of AC-292.3 (refusals change nothing), AC-292.9 (end) and the `continues:` part of AC-292.10 pass, plus unit tests of the brief and status.

## t7 — build_path on run records, the continues line of runs begin, the per-path report

**Files:** scripts/cplat/runs.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_build_path.py
**Covers:** AC-292.10, AC-292.12
**Goal:** every build and ship record holds `build_path`; `runs begin build` prints `continues: one-session build` on a marked branch; `runs report` shows the `Build paths:` lines and `build_paths` JSON.

**Implementation notes:**
- In the `begin` handler for kinds `build` and `ship`: `set_section(rid, "build_path", onesession_state.path_of(repo, spec))`, and the `continues:` line when it is `one-session`; recording never fails the command.
- `runs_report.aggregate`: group kept build/ship records by `build_path` (missing reads as `role-agents`); runs, total and median cost (`_known_cost`), median minutes, fix rounds (one-session: `one_session.rounds`; role-agents: `fix-round` agent events), stops.
- `render_text` adds the block after the runs per kind; the JSON key is additive.

**Done when:** the AC-292.12 report acceptance tests and the `runs begin` part of AC-292.10 pass, plus unit tests of the grouping with old records.

## t8 — Ship with --one-session (start, pr, land, Stop hook, report, detach)

**Files:** scripts/cplat/ship.py, scripts/cplat/ship_handoff.py, scripts/cplat/ship_report.py, tests/cplat/test_ship_one_session.py
**Covers:** AC-292.1, AC-292.2, AC-292.3, AC-292.8, AC-292.10, AC-292.11
**Goal:** design.md "Ship" in full; without the flag every step stays as today.

**Implementation notes:**
- `ship start --one-session`: `onesession_state.refusal` right after `shapecmd.resolve`, before `claim`, state or run record; `--merge` combinations exit 2 with the design.md line; state keys `build_path`, `merge: false`, phase `build`; resume prints `continues: one-session build` from the state key or `is_one_session`; `merge_flag` can never turn `merge` on for such a run.
- `ship_handoff.detach` passes `--one-session` in the headless prompt flags.
- `open_pr`: refuse unless `review_current`; body through `onesession_state.pr_body` before `_summary`.
- `land`: RED → `add_round` (stop via `escalate` cause `code`, PR open and `not ready`) or `BackToBuild`; GREEN → stale review `BackToBuild`, current review → `done` with the `ready:` line; `Unresolvable` and `merge_lock.Conflict` → `escalate` cause `decision` and `LandStopped`, never `land_replan`.
- `gate`: block text and the no-progress reason from `unfinished_line` in phase `build` of a one-session run.
- `ship_report.data/lines`: the path line instead of `plan: <n> tasks`.

**Done when:** the acceptance tests of AC-292.11, the ship parts of AC-292.3, AC-292.8 and AC-292.10, and the "ship without the flag is unchanged" guard of AC-292.2 pass, plus unit tests for the merge refusals and the land branches.

## t9 — PR texts, cplat pr open refusal, eval gate and benchmark exclusion

**Files:** scripts/cplat/runs_built.py, scripts/cplat/pr_summary.py, scripts/cplat/pr_open.py, scripts/cplat/evalgate.py, scripts/cplat/runs_bench.py, tests/cplat/test_pr_one_session.py
**Covers:** AC-292.5, AC-292.7, AC-292.12
**Goal:** a one-session PR names its path, rounds, fault-check line and change table and never claims tests-first; one-session records never count for the gate or a benchmark baseline.

**Implementation notes:**
- `pr_summary._review`: for a one-session spec `one-session build, rounds <r> of 3`; the fault-check line from `verification.md`'s `## Fault check` is the first item of "Risks and follow-ups" when it is `incomplete` or `skipped`.
- `runs_built.collect/render`: `Build path: one-session, rounds <r> of 3` line for a record with `build_path: one-session`.
- `pr_open`: on a one-session branch without `review_current` exit 2 with the `not ready:` line; body through `onesession_state.pr_body`; append the `Changed tests and checks` table of `verification.md`.
- `evalgate.verdict_runs` and `model_diff`: skip `is_one_session_record`; `runs_bench`: copy children's `build_path` into `benchmark.build_path`.

**Done when:** the AC-292.12 PR and gate acceptance tests and the PR parts of AC-292.5 and AC-292.7 pass, plus unit tests of the gate filter.

## t10 — submit, the detached drive and wait

**Files:** scripts/cplat/onesession_drive.py, tests/cplat/test_onesession_drive.py
**Covers:** AC-292.4, AC-292.5, AC-292.6, AC-292.7, AC-292.8, AC-292.9, AC-292.10
**Goal:** design.md `submit`, `drive` steps 1–8 and `wait` with their exact lines and exit codes.

**Implementation notes:**
- `submit`: dirty tree exit 2; `--not-done` → the AC-292.9 stop; passed tree → `passed:`; running drive → `running:`; previous outcome passed on another tree → `add_round`; start `drive` with `detached.cplat_cmd()` in its own process group, record pid, commit and step in the state.
- `drive`: checks (t5) → on red `add_round`/stop; fault check `mutation.mutate_copy(..., limit=20, budget=1800, all_tests=True)` and `one_session_line`; `onesession_changes.collect` against `git merge-base origin/main HEAD`; `onesession_review.review` with one retry, then `review failed`; `render_verification`, `mutation.scan_verification`, signed commit with the round trailer; refused → `add_round`/stop; passed → `set-status done`, `spec index`, commit, outcome with `tree_key`.
- A stop in a ship run calls `ship.escalate` with the cause of design.md; in a build run it ends the run `escalated`.
- `wait`: follows the drive record and the state, prints `WAIT:` lines every 180 s, ends with the design.md table; exit 2 at its timeout; records the wait like `waits`.
- `runs.set_section(rid, "one_session", {...})` after each outcome; the reviewer counted with `runs_agents.spawned("reviewer", …)`.
- A check or review already recorded for the commit is never run again (AC-292.10).

**Done when:** the acceptance tests of AC-292.4, AC-292.6, AC-292.8, AC-292.9 (submit), the round and resume parts of AC-292.10 and the record parts of AC-292.5 and AC-292.7 pass, plus unit tests with replaced checks, mutation and reviewer.

## t11 — Headless without units or Agent tool, cplat next, test-diff refusal

**Files:** scripts/cplat/headless.py, scripts/cplat/nextstate.py, scripts/cplat/spec.py, tests/cplat/test_headless_one_session.py
**Covers:** AC-292.1, AC-292.2, AC-292.9, AC-292.10
**Goal:** unattended one-session runs stay one building session, end with the AC-292.9 stop instead of a new session, and nothing adds the option by itself.

**Implementation notes:**
- `headless`: `unit_mode` false when the prompt has `--one-session` or `onesession_state.is_one_session(repo, spec)`; `session_tools` drops `Agent` and `SendMessage` for such a prompt.
- After a session of such a run: no passed outcome, no live drive, not a usage-limit pause → `onesession.end(repo, spec, "session-ended")`, stop reason `done` or `escalated`; a used-up budget → `end(..., "budget")`.
- `nextstate`: a spec whose feature branch carries the marker → reason `building on the one-session path`, command without `--one-session`, no plan command.
- `spec.py` `test-diff` without a base: on a one-session branch exit 2 with the design.md line, before `testdiff_base.resolve`.
- Guard: no code path of the dispatcher or `/system:ship` builds a prompt with `--one-session` (assert in the unit test over `dispatch_*.py` and `appship*.py` prompt builders).

**Done when:** the acceptance tests of AC-292.2 (guards), the headless parts of AC-292.1, AC-292.9 and AC-292.10 pass, plus unit tests of `unit_mode` and `session_tools`.

## t12 — build.md and ship.md hand over to the one-session path

**Files:** plugins/component/commands/build.md, plugins/component/commands/ship.md, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/commands/ship.yml, plugins/component/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-292.1, AC-292.2, AC-292.11
**Goal:** both commands accept `--one-session` and hand the session to `cplat component build one-session start` without changing a step of today's path.

**Implementation notes:**
- build.md: usage `[--one-session]`; one sentence at the top of Phase 0: with `--one-session`, or a `continues: one-session build` line from step 0, run `cplat component build one-session start <id>` and follow what it prints instead of the phases, with its reason.
- ship.md: usage `[--one-session]`; pass it to `ship start`; Phase `build` of a one-session run: `cplat component build one-session start <id> --ship` and follow it; Phase `land`: `ready:` ends the run for a person to merge.
- A register entry (`practice`, reason, `source: spec 292`) per new rule sentence; `cplat platform rules check` passes and the prompts stay within `baseline.prompt_bytes` (no rebaseline).
- component plugin 1.41.0 → 1.42.0 in both files.

**Done when:** `cplat platform rules check` and `devbox run validate` pass, and the prompt-structure acceptance tests of AC-292.1 and AC-292.11 (the commands point to `one-session start`) pass.

## t13 — Reader docs, orchestration model and changelog fragment

**Files:** docs/AGENTS.md, docs/unattended-delivery.md, docs/run-records.md, site/src/content/docs/concepts/delivery-flow.md, docs/changelog.d/292-one-session-build.added.md
**Covers:** []
**Goal:** the spec's `docs: needed`: readers learn when and how to try `--one-session`, its refusals, the 3-round limit, the person merge, and the `build_path` field.

**Implementation notes:**
- AGENTS.md: the one-session path in the Overview diagram and a paragraph under "Feature branch and PR lifecycle" (ADR-181).
- unattended-delivery.md: a section "Build in one session (try it)" with the command, refusals, what `submit`/`wait` print, the stop at the open PR.
- run-records.md: `build_path` and the `one_session` section; `runs report` "Build paths".
- site delivery-flow page: one short paragraph and a link to the guide.
- Changelog fragment `added`: the option, not the default, a person merges.

**Done when:** `devbox run quality` (links, docs check) passes.
