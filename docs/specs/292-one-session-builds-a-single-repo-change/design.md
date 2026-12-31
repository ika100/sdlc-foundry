# Design — 292 One session builds a single-repo change, as an option

## Decisions

- **The command session is the building session; everything after it is `cplat`.** `/component:build|ship <id> --one-session` runs `cplat component build one-session start`, which prints the brief, and the same session writes code, tests and docs. When it is finished it runs `one-session submit`: plain code runs the checks, the fault check, lists changed tests and loosened checks, starts the reviewer as its own `claude -p` process and judges its verdicts. No coordinating session and no subagent sits between the builder and the reviewer, because coordination is the cost this option removes (note 8, AC-292.1, AC-292.4). ADR: [ADR-181](../../adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md).
- **`submit` starts a detached driver; the session waits with `one-session wait`.** Checks, a fault check of up to 30 minutes and an Opus review add up to more than one Bash call may last. So `submit` returns at once and `wait` follows the run in 540 s slices with the exit codes every cplat wait uses (ADR-082). The driver is started with `detached.cplat_cmd()`, so it outlives an `uv run`.
- **The brief lives in `cplat` output, not in a new prompt file.** build.md and ship.md each get one line that hands over to `one-session start`; the rules of the path (no subagent, commit with `-s`, submit, `--not-done`) are printed by `start`, as `briefing.py` already does for unit sessions. This keeps the prompts inside `baseline.prompt_bytes` (about 1,000 bytes are left) without a benchmark-gated raise.
- **The reviewer is started by `cplat` with `--tools Read,Glob,Grep` and a prompt built in code.** It cannot change files because it has no Write, Edit or Bash tool, and it cannot see what the builder said because `cplat` alone composes its input from records: the spec, the diff against the merge base with `origin/main`, the check results, the survivors, the change list (AC-292.6). Its model is the `model:` of `plugins/svc/agents/reviewer.md` (opus). `reviewer.md` stays unchanged, so the `test-review` benchmark is not triggered and today's path keeps its reviewer as it is.
- **`cplat` writes `verification.md` from the verdicts** in today's `**Result:** pass|fail` form, so `cplat spec set-status done` and the PR summary read it unchanged (note 5).
- **The path is recorded in git.** `one-session start` commits `docs(spec): start building <id>` with the trailer `Build-path: one-session`; each review commit carries `One-session-round: <r>`. Any later command, in any worktree, finds the path and the rounds from the feature branch, and `cplat platform runs begin build` and `ship start` print `continues: one-session build` (AC-292.10, A11). The local state file only caches check results per commit.
- **Staleness is the code tree, not the commit.** A review is current while `tree_key(HEAD)` (sha256 over the paths and blob ids of the committed tree, leaving out what `ci_reuse.is_doc` calls a doc) equals the reviewed key, so committing `verification.md` or a status change keeps it current, and any change to code, a test or a check setting makes it stale (AC-292.11).
- **One round counter, counted when findings go back.** A red check or a refusal adds a round while fewer than 3 are used; with 3 used it stops the build. A submit whose previous outcome was `passed` on another tree (a change after the review, e.g. for a red CI) adds a round too. A red CI in `ship land` is a red check: with 3 rounds used it stops (AC-292.8, AC-292.11).
- **Platform checks are its `ci` recipe.** The platform repo has no separate `lint`, `typecheck` or `security` recipe; `devbox run ci` (`scripts/ci-local.sh`) runs them, so the platform's check list is `ci` and `trace`.
- **The fault check runs the full fast suite per fault.** On this path tests need not name a criterion, so `cplat spec mutate --one-session` runs `devbox run test-fast -- -x` instead of only the tests that name the spec's criteria (A6). The per-fault cut-off stays 120 s; when 20 faults do not fit into 1,800 s the result says how many were tried (note 6).
- **A conflict with `main` stops for the person.** There is no plan to re-plan, so `ship land` escalates with cause `decision` instead of `land_replan.back_to_build` (A12).
- **The unattended merge is refused at every entry.** A one-session ship run has `merge: false` from its start, `ship start --merge` on it exits 2, and nothing that resumes it (`--detach`, headless, the dispatcher) can set `merge` again, because ADR-028 rests the unattended merge on tests written before the code (note 2, A2).
- **The PR body is corrected in code.** `cplat pr open` and `cplat component ship pr` replace the checklist line about acceptance tests written before the code with the one-session line, so no prompt has to remember it (note 7, AC-292.12).
- **`cplat spec test-diff` refuses a one-session branch** instead of falling back to every test file that names a criterion, because that fallback would report the builder's new tests as changed ones (note 4).
- **Headless sessions of the path have no Agent tool.** `cplat headless` drops `Agent` and `SendMessage` from `--tools` for a one-session prompt, so AC-292.1 holds in unattended runs by construction, not by instruction.
- Note 1 (ADR), note 3 (code that expects a plan), note 9 (`cplat deps patch` first) and note 10 (prompt-only platform changes get the skipped line) are followed as written; no note is departed from.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/onesession_state.py` | constants, refusals, git marker and rounds, tree key, state file, `unfinished_line`, `review_current`, `is_one_session_record`, `pr_body` | new |
| `scripts/cplat/onesession_changes.py` | AC-292.7 list of changed, removed or skipped tests and loosened checks from the diff | new |
| `scripts/cplat/onesession_checks.py` | runs the shape's checks on one commit and records each result | new |
| `scripts/cplat/onesession_review.py` | reviewer input and prompt, the `claude -p` call, parsing and judging verdicts, rendering `verification.md` | new |
| `scripts/cplat/onesession.py` | CLI `start`, `status`, `end`; the brief; routes `submit`, `wait`, `drive` | new |
| `scripts/cplat/onesession_drive.py` | `submit`, the detached `drive` (checks → fault check → changes → review → done) and `wait` | new |
| `scripts/cplat/buildcmd.py` | routes `cplat component build one-session …` | changed |
| `scripts/cplat/mutation.py` | `--one-session`: whole fast suite, budget 1,800 s, at most 20 faults, the AC-292.5 lines | changed |
| `scripts/cplat/runs.py`, `runs_report.py` | `build_path` on build and ship records, the `continues:` line of `runs begin`, the per-path report | changed |
| `scripts/cplat/runs_built.py`, `pr_summary.py`, `pr_open.py` | path and rounds in the PR, the fault-check line, the not-ready refusal and body fix of `cplat pr open` | changed |
| `scripts/cplat/evalgate.py`, `runs_bench.py` | one-session records never count for the gate or as `full` | changed |
| `scripts/cplat/ship.py`, `ship_handoff.py`, `ship_report.py` | `--one-session` on `ship start`, `pr`/`land` rules, the Stop-hook text, the report | changed |
| `scripts/cplat/headless.py`, `nextstate.py`, `spec.py` | no unit mode and no Agent tool for the path, end of an unfinished session, `cplat next`, the test-diff refusal | changed |
| `plugins/component/commands/build.md`, `ship.md` | one hand-over line each, `--one-session` in the usage | changed |

## Contract

### Constants and helpers (`onesession_state`)

`SHAPES = ("service-python", "library-python", "platform")` · `MAX_CRITERIA = spec.MANY_CRITERIA` (12) · `ROUND_CAP = 3` · `FAULT_BUDGET = 1800` · `FAULT_MAX = 20` · `MARKER = "Build-path: one-session"` · `ROUND_TRAILER = "One-session-round"` · `STATE_FILE = "cplat-one-session.json"` (in the worktree's git dir, ADR-051).

```python
def refusal(repo: Path, sp: Spec) -> str | None          # the first reason of AC-292.3 (table below), else None; reads only
def is_one_session(repo: Path, spec_id: str) -> bool      # MARKER on HEAD's history or on feature/<id>
def path_of(repo: Path, spec_id: str | None) -> str       # "one-session" | "role-agents"
def rounds(repo: Path, spec_id: str) -> int               # state, else the highest ROUND_TRAILER on the branch, else 0
def add_round(repo: Path, spec_id: str, cause: str) -> bool   # True: counted; False: ROUND_CAP was used, the build stops
def tree_key(repo: Path, rev: str = "HEAD") -> str
def review_current(repo: Path, spec_id: str) -> bool      # outcome passed and reviewed tree_key == tree_key(HEAD)
def unfinished_line(repo: Path, spec_id: str, not_done: list[str] = ()) -> str | None
def is_one_session_record(rec: dict) -> bool              # rec["build_path"] or rec["benchmark"]["build_path"] == "one-session"
def pr_body(body: str, rounds: int, fault_line: str) -> str   # the checklist fix and the path line (below)
```

`pr_body` removes the line `- [x] Acceptance tests were written from the approved spec before the code` (and its `[ ]` form) and adds `- [x] Built in one session: tests were written with the code; checks, a fault check and an independent review judged them` plus `**Build path:** one-session, rounds <r> of 3 · <fault-check line>` after the first heading.

### Commands

```
cplat component build one-session start <spec> [--ship] [--budget KEY=VALUE]...
cplat component build one-session submit <spec> [--not-done AC-<n>]...
cplat component build one-session wait <spec> [--timeout SECONDS]          (default 540)
cplat component build one-session status <spec> [--json]
cplat component build one-session end <spec> --reason session-ended|budget [--not-done AC-<n>]...
cplat component build one-session drive <spec> --commit <sha>              (internal: started detached by submit)
```

**start.** Checks in this order and stops at the first, before any branch, file, status, claim or run record changes (AC-292.3):

| Reason line after `one-session build refused: ` |
|---|
| `<id> is <status>; only an approved spec is built` (status not `approved` or `building`) |
| `shape <shape> has no fault check (one-session builds need service-python, library-python or platform)` |
| `<id> is a part of system spec <parent>` |
| `<id> has <n> active criteria (at most 12)` |
| `today's path has started: plan.md exists` |
| `today's path has started: acceptance tests committed in <sha7>` (a commit whose subject has `acceptance tests for <id>` on HEAD or `feature/<id>`) |

The refusal prints that line, then `today's path: /component:build <n>` (`--ship`: `/component:ship <n>`), exit 1. A spec that is already on the path skips the refusals except the status check.

Fresh start: switch to `feature/<id>` (from `main` when missing), `cplat spec set-status <id> building`, commit `docs(spec): start building <id>` with `-s` and the trailer `Build-path: one-session`, write the state, set `build_path: one-session` on the run record. Output:

```
one-session build: <id> on feature/<id> (rounds 0 of 3)
<the brief>
next: write code, tests and docs, commit with `git commit -s`, then `cplat component build one-session submit <n>`
```

Resume (marker present): first line `continues: one-session build`, then `rounds <r> of 3 used; last commit <sha7>: <checks running | red | refused | passed | not submitted>`, then each open finding as `wait` prints it, then the brief. Exit 0.

The brief: every active criterion in full, the non-goals, the contract of `design.md` when one exists, and these rules, each with its reason: one session writes code, tests and docs and starts no subagent (the review needs an author who is not the reviewer); every criterion gets a test that names it in the repo's tagging idiom (the trace check and the reviewer look for it); commit with `git commit -s` and never `--no-verify`; a change to a test that exists on `main` or to a check setting is listed for the reviewer and needs a criterion that asks for it; run tools through `devbox run` / `cplat quiet`; when finished `submit`, with `--not-done <id>` for each criterion that is not done; never push or open a PR yourself (ship: `cplat component ship pr`; build: `cplat pr open`, with the PR body of `build-pr.md`).

**submit.** Exit 2 `commit your work first: <n> changed files` on a dirty tree. `--not-done` given → AC-292.9 stop (below), exit 4. HEAD's tree already passed → `passed: <sha7>` and the `next:` line, exit 0. A driver already running for HEAD → `running: <step> since <time>`, exit 0. Else: when the previous outcome is `passed` on another tree key, `add_round`; start the driver; print `started: checks and review of <sha7> (rounds <r> of 3 used)` and `next: cplat component build one-session wait <n>`, exit 0.

**wait.** Progress `WAIT: <step> (<m> min)` every 180 s. Endings:

| Exit | First line | Then |
|---|---|---|
| 0 | `PASSED: <sha7>: checks green, review passed (<k> of <k> criteria met)` | the fault-check line, `changed tests and checks: <n> listed, all allowed` or `none listed`, `next: cplat component ship phase pr` (ship) or `next: cplat pr open --spec <id> --title "<title>"` (build) |
| 1 | `FINDINGS: round <r> of 3` | one line per finding (below), then `fix them, commit, and submit again` |
| 2 | `TIMEOUT: <step> still running; run the wait again` | — |
| 4 | `STOPPED: <reason>` | one line per open finding, `no PR is opened; the commits stay on feature/<id>` (ship with an open PR: `<pr> stays open and is not ready`) |

Finding lines: `- <check>: red — <summary line> (log <path>)`; for a red `security`: `- security: red — … ; try \`cplat deps patch\` first`; `- <AC id>: not met — <reason>`; `- <AC id>: no verdict`; `- <fault id> <file>:<line> <what>: gap — <reason>`; `- <fault id>: no verdict`; `- <item id> <kind> <file>:<line>: refused — <reason>`; `- <item id>: no judgement (counts as refused)`.

Stop reasons: `after 3 rounds: <n> open findings` (AC-292.8); `not finished in one session: <n> of <m> criteria done, missing: <ids>` followed by `split the spec with /component:spec, or build it on today's path from a clean branch: /component:plan <n>` (AC-292.9); `review failed: <why>` (the reviewer process failed twice; no round, cause `environment`). A stop sets the run outcome `escalated` (build) or calls `ship.escalate` (ship: cause `code` for the round limit, `decision` for not finished, `environment` for review failed). The spec stays `building`.

**drive** (one commit, never in the session's process):
1. Checks (`onesession_checks.run(repo, sp, sha)`), in order, each `devbox run <recipe>` logged like `cplat quiet`, skipped when the state holds a result for this `sha`: service-python `lint, typecheck, test, security, image-build, trace`; library-python `lint, typecheck, test, security, trace`; platform `ci, trace`. `trace` is `cplat spec trace <id>`: green when every active criterion has a test. HEAD or the tree changing during a check discards the run: `changed during the checks: submit again` (exit 1 of wait, no round).
2. Any red → outcome `red`, `add_round` (False → stop).
3. Fault check: `mutation.mutate_copy(..., limit=20, budget=1800, all_tests=True)` (in a temporary worktree, so the session's tree never holds a fault).
4. Change list: `onesession_changes.collect(repo, base, "HEAD")`, `base = git merge-base origin/main HEAD`.
5. Review (below). Malformed or failed call: one new reviewer; a second failure stops with `review failed`.
6. Write `verification.md`; commit `docs(spec): verify <id> (one-session round <r>)` with the trailer `One-session-round: <r>`; `mutation.scan_verification` runs the secrets scan on it.
7. Refused → outcome `refused`, `add_round` (False → stop). Passed → `cplat spec set-status <id> done`, `cplat spec index`, commit `docs(spec): <id> done`; outcome `passed` with the reviewed `tree_key`.
8. Record on the run: the `one_session` section (Run records).

**end.** With an outcome `passed`, or a stop already recorded: prints nothing new, exit 0. Else prints the AC-292.9 stop (missing ids: active criteria `cplat spec trace` finds no test for, plus `--not-done`, plus, when both are empty, every criterion without a `met` verdict on the current tree), records it, exit 4. Called by `cplat headless` and the ship Stop hook.

**status --json:**

```json
{"spec": "<id>", "path": "one-session", "rounds": 1, "cap": 3, "outcome": null,
 "head": "<sha>", "review_current": false,
 "drive": {"commit": "<sha>", "step": "checks|fault|review", "started": "<ISO>"},
 "last": {"commit": "<sha>", "outcome": "red|refused|passed",
          "checks": [{"name": "lint", "result": "green|red", "summary": "<line>", "log": "<path>"}],
          "fault": {"status": "done|incomplete|skipped", "selected": 12, "tried": 12, "caught": 11,
                    "survivors": [{"id": "F1", "fault": "<file>:<line> <what>"}], "line": "<AC-292.5 line>"},
          "changes": [{"id": "C1", "kind": "test changed", "file": "<path>", "line": 12, "detail": "<test or setting>"}],
          "findings": ["<finding line>"]},
 "stop": null}
```

`outcome`: `null` (building), `passed`, `stopped`. `stop`: `{"reason": "<stop reason>", "findings": [...]}`. Not one of the public outputs of spec 263; `cplat next --json` keeps its schema (only its reason text is new).

### Fault check (`cplat spec mutate --one-session`)

`--one-session` sets `--max 20 --budget 1800` and runs `devbox run test-fast -- -x` (the whole fast suite) per fault, cut off at `TIMEOUT` (120 s) each. Result fields `selected` (faults found, at most 20), `tried`, `caught`, `survivors`. One line, used verbatim in `verification.md`, the PR summary and the final report (AC-292.5):

- all tried: `fault check: <caught> of <selected> faults caught`
- not all tried (budget, or a setup error): `fault check incomplete: <tried> of <selected> faults tried`
- no fault found on a changed source line (e.g. only prompts or templates changed in the platform repo): `fault check skipped: no changed source line`

No line and no score stops the build. Without `--one-session` the command behaves exactly as today (90 s, tests that name the criteria).

### Change list (AC-292.7)

`collect(repo, base, rev) -> list[Item]`, `Item = {"id": "C<n>", "kind", "file", "line", "detail"}`, from `git diff base..rev`, ordered by file and line:

| Kind | Found when |
|---|---|
| `test removed` | a test function or method of a test file (`spec.repo_test_globs`) that exists at `base` is gone at `rev` (file deleted, renamed away, or function removed) |
| `test changed` | such a function's source differs (ignoring formatting, comments and docstrings, as `testdiff_neutral` judges) |
| `test skipped` | such a function gains a skip or xfail (`pytest.mark.skip`, `skipif`, `xfail`, `pytest.skip(`, `unittest.skip`, `skipTest(`) |
| `coverage lowered` | a lower `fail_under` / `--cov-fail-under` value in `pyproject.toml`, `setup.cfg`, `.coveragerc`, `pytest.ini`, `devbox.json` or `scripts/ci-local.sh` |
| `test excluded` | an added `--ignore`, `--deselect`, `-k "not …"` or `norecursedirs`, or a narrowed `testpaths`, in those files |
| `path excluded` | an added `omit`, `exclude` or `extend-exclude` entry for coverage, ruff, mypy or bandit |
| `rule disabled` | an added `ignore`, `extend-ignore`, `per-file-ignores`, `disable_error_code`, `ignore_errors`, bandit `skips`, or a removed check step of a `devbox.json` recipe or `scripts/ci-local.sh` |
| `rule suppressed` | an added `# noqa`, `# type: ignore`, `# nosec`, `# pragma: no cover` or `# pylint: disable` on a changed line of any Python file |

Tests added to an existing file and new test files are never listed. The list goes to the reviewer, into `verification.md` and into the PR.

### Review (AC-292.6, AC-292.7)

Call: `claude -p <prompt> --output-format stream-json --verbose --model <reviewer.md model> --tools Read,Glob,Grep --max-turns 80`, cwd the repo, a new session, a 30-minute timeout, environment without `CPLAT_UNIT`. `CPLAT_CLAUDE` replaces the executable (tests). Usage is recorded as a `reviewer` agent of the run.

Prompt sections, built only from records: `SPEC` (spec.md verbatim), `DIFF` (`git diff <base>..HEAD`; above 200,000 bytes the stat plus "read the changed files"), `CHECKS` (name and result of each), `SURVIVORS` (`F<n> <file>:<line> <what>`, or `none`), `CHANGES` (the items, or `none`), the rules (judge only from the files and these sections; every test you name must assert what the criterion states; a test that asserts less is `not met`), and the reply schema. No commit message, no session text, no brief.

Reply: the last JSON object of the final message:

```json
{"criteria": [{"id": "AC-292.1", "verdict": "met|not met", "test": "tests/cplat/test_x.py::test_y", "reason": "<one line>"}],
 "survivors": [{"id": "F1", "verdict": "gap|not observable", "reason": "<one line>"}],
 "changes": [{"id": "C1", "verdict": "allowed|refused", "criterion": "AC-292.3", "reason": "<one line>"}]}
```

Judging: refused when any active criterion has no entry, `not met`, or `met` without a `test`; any survivor has no entry, `gap`, or `not observable` without a reason; any change item has no entry, `refused`, or `allowed` with neither a `criterion` nor a reason why the test still checks as much as before. Ids the input did not list are ignored.

### verification.md (written by `cplat`)

```markdown
# Verification — <id>

**Result:** pass | fail
**Build path:** one-session · rounds <r> of 3 · reviewed <sha7>

## Criteria
| Criterion | Verdict | Test | Reason |

## Changed tests and checks
| Item | Kind | Where | Judgement | Reason |          (or: None listed.)

## Fault check
<the AC-292.5 line>
| Fault | Verdict | Reason |                          (one row per survivor)

## Checks
| Check | Result |
```

### Ship (`cplat component ship`)

- `start <spec> --one-session [--detach] [--budget …]`: the refusals of `one-session start` first (`today's path: /component:ship <n>`); `--one-session` with `--merge` → exit 2 `one-session ship never merges: a person merges the PR`; the same message as a refusal for `--merge` on a run whose state has `build_path: one-session`. New state keys `build_path: "one-session"`, `merge: false`, phase `build` (no `plan`). A resume (state key or git marker, with or without the flag) prints `continues: one-session build`. `--detach` passes `--one-session` into the headless prompt.
- `pr`: on a one-session run, unless `review_current` → exit 1 `not ready: checks and review have not passed for <sha7>; run cplat component build one-session submit <n>`. The body passes through `pr_body`; the summary names the path, the rounds and the fault-check line, and the body gets the `Changed tests and checks` table of `verification.md`.
- `land`: RED → `add_round`; False: stop as AC-292.8 (`escalate` cause `code`, the PR stays open, `not ready`); True: `back to build: red CI on <pr>; fix in the building session and submit again` (exit 3). GREEN with `review_current` false → `back to build: changed after the review (<sha7>); submit again` (exit 3). GREEN and current → phase `done`, `ready: <pr> passed CI and the review; a person merges it, then /component:ship <n> waits for dev`. A conflict with `main` (`land_merge.Unresolvable`, `merge_lock.Conflict`) → `escalate` cause `decision` `conflict with main: a person resolves it (a one-session build is not re-planned)`, `STOPPED:` exit 1.
- Stop hook (`ship gate`), phase `build` of a one-session run: the block text is `run cplat component build one-session submit <n> (with --not-done <id> for each criterion that is not done)`; the no-progress escalation's reason is `unfinished_line`.
- `ship_report`: `path: one-session, rounds <r> of 3, <fault-check line>` instead of `plan: <n> tasks`.
- After the person merged, `ship start` finds the merged run as today (`merged_run`) and goes on at `deploy`.

### `cplat pr open --spec <id>` (build without ship)

On a one-session branch without `review_current` → exit 2 with the same `not ready:` line. Otherwise as today, with the body through `pr_body`; the how-built block and the summary carry the path and rounds.

### Headless and `cplat next`

- `cplat headless`: unit mode is off when the prompt has `--one-session` or `is_one_session(repo, spec)`; such sessions get `--tools` without `Agent` and `SendMessage`. A session that ends in phase `build` (ship) or with no passed outcome (build), with no driver running and not paused for a usage limit, ends the run with `one-session end <spec> --reason session-ended`; a used-up budget with `--reason budget`. No further session is started for it. The budget is today's default for a run without a plan (A10).
- The dispatcher, `/system:ship` and `cplat next` never add `--one-session`. `cplat next` lists a spec whose feature branch carries the marker as `building on the one-session path` with `/component:ship <n>` and no `/component:plan` command.
- `cplat spec test-diff` without a base on a one-session branch: exit 2 `ERROR: no base: <id> is built on the one-session path; its review judges changed tests (cplat component build one-session status <n>)`.

### Run records (AC-292.12)

- Every record of kind `build` or `ship` gets `build_path: "one-session" | "role-agents"` when it starts (`runs begin build|ship`, `ship start`), from `path_of`; `one-session start` sets `one-session`. A record without the field reads as `role-agents`.
- One-session runs add `one_session: {"rounds": int, "outcome": "passed|stopped|null", "stop": "<reason>|null", "fault": {"status", "selected", "tried", "caught"}, "changes": int, "reviews": int}`.
- `cplat platform runs report` prints `Build paths:` with one line per path: `  <path>: runs <n>, cost USD <total> (median <m>), minutes median <m>, fix rounds <avg> per run, stops <n>`; `--json` key `build_paths: {"one-session": {"runs", "cost_usd", "cost_median_usd", "minutes_median", "fix_rounds_avg", "stops"}, "role-agents": {…}}`. Fix rounds: `one_session.rounds` for one-session, the run's `fix-round` agent events for role-agents. Stops: outcome `escalated` or `one_session.outcome == "stopped"`.
- `runs_built` (the PR's "How this was built") adds `Build path: one-session, rounds <r> of 3` and never the acceptance-tests-first line for such a run.
- `evalgate` drops every record for which `is_one_session_record` holds, from the graded runs, the token baseline and the model diff. `runs_bench` copies the build path of its child runs into `benchmark.build_path`. Spec 291's comparison, when it is built, counts a run as `full` only when `is_one_session_record` is false.
