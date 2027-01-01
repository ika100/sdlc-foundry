---
spec_id: 297-probe-subagent-commands-before-an
shape: platform
spec_hash: 0c418f15d8f5
summary: After the static checks, one capped probe session per repo and hour starts each shell-using role agent in a real agent worktree and tries its commands; a refusal fails the preflight as subagent-probe, and a later refusal stop after a passed probe is counted
tasks:
  - id: t1
    title: Add preflight_roles (the commands per role and the probe lines)
    files: [scripts/cplat/preflight_roles.py]
    covers: [AC-297.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: Add preflight_snapshot (repo snapshot, clean-up of the probe's footprint, comparison)
    files: [scripts/cplat/preflight_snapshot.py]
    covers: [AC-297.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Add preflight_probe_cache (per-clone probe record, inputs key, lock and reservation)
    files: [scripts/cplat/preflight_probe_cache.py]
    covers: [AC-297.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: Carry probe passed on a refusal escalation and report probe_missed
    files: [scripts/cplat/escalation_rules.py, scripts/cplat/runs.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py]
    covers: [AC-297.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: Document the subagent-probe category, --add-dir and the probe; add the changelog fragment
    files: [docs/run-gates.md, docs/changelog.d/297-probe-subagent-commands-before-an.added.md]
    covers: [AC-297.3, AC-297.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Add preflight_session (prompt, argv, running the session with its limits, reading the stream) and keep its usage out of the run
    files: [scripts/cplat/preflight_session.py, scripts/cplat/runs_usage.py]
    covers: [AC-297.2, AC-297.3, AC-297.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t6
    title: Add preflight_subagents (the probe step, fixes, output lines, run-log section)
    files: [scripts/cplat/preflight_subagents.py]
    covers: [AC-297.1, AC-297.2, AC-297.3, AC-297.4, AC-297.5, AC-297.6]
    parallel_safe: true
    depends_on: [t1, t2, t3, t4]
  - id: t7
    title: Run the probe after AC-207.6 from preflight.check and headless; add --add-dir; seams for the tests
    files: [scripts/cplat/preflight.py, scripts/cplat/headless.py, tests/cplat/conftest.py, tests/cplat/probe_stream.py, tests/cplat/units131_support.py, tests/cplat/seam178_world.py]
    covers: [AC-297.2, AC-297.3, AC-297.7, AC-297.8]
    parallel_safe: false
    depends_on: [t5, t6]
---

# Plan — 297 Probe subagent commands before an unattended unit

[design.md](design.md) holds the contract: line texts, details and fixes, interfaces, the stream the probe reads, the
snapshot and the record. [ADR-188](../../adr/188-preflight-asks-claude-code-in-a-capped-probe-session.md) holds the
decision. The change touches no agent or command prompt, template or plugin file, so there is no plugin version bump
and no rules-register entry. Levels: t1, t3, t4, t5, t8 → t2 → t6 → t7.

## t1 — Add preflight_roles (the commands per role and the probe lines)

**Files:** scripts/cplat/preflight_roles.py
**Covers:** AC-297.1
**Goal:** cplat knows, per shell-using agent of the run, the exact command texts its role sends.

**Implementation notes:**
- `RoleProbe`, `role_commands(folder, specs, agents, base)` and `lines(probes)` as in the design's interfaces.
- Keep the agents in the order given (the spec-207 role table); skip an agent whose role is not in
  `preflight_agents.BUILD_ROLES` or whose `bash` is false.
- coder: `preflight_rules.coder_commands(folder, specs)` unchanged. tester: `preflight_rules.ADD`,
  `preflight_rules.COMMIT`, then the `devbox run …` items of the coder list. reviewer, security, quality:
  `git diff <base>...HEAD`, `git log --oneline <base>..HEAD`.
- `lines`: `probe: <role>: ` followed by the commands joined with `; `.
- Read-only; imports `preflight_rules` and `preflight_agents` only.

**Done when:** the AC-297.1 unit tests pass: each role's list, plan-named devbox scripts for coder and tester,
`devbox run test` without any, the deployment agent left out, and the line format.

## t3 — Add preflight_snapshot (repo snapshot, clean-up of the probe's footprint, comparison)

**Files:** scripts/cplat/preflight_snapshot.py
**Covers:** AC-297.4
**Goal:** whatever the probe session did, the repo is left as it was, and cplat can prove it.

**Implementation notes:**
- `Snapshot`, `take`, `clean_up`, `differences` exactly as the design's "Snapshot" section.
- Remove only worktrees under `<repo>/.claude/worktrees/` that appeared, and only branches those worktrees had checked
  out that were not refs before. Never reset another ref (dispatcher units share the clone).
- Rewrite or delete only the project and local settings files. The user and managed layers and
  `preflight_trust.config_file()` are compared, never opened for writing.
- `clean_up` never raises (each git call `check=False`, each file step in its own `try`), so the caller's `finally`
  always reaches `differences`.

**Done when:** the AC-297.4 unit tests pass: an agent worktree with a new branch and a commit is removed with its
branch; a created `.claude/settings.local.json` is deleted and a changed one restored; `differences` is `[]` after
clean-up and names each item when it cannot be undone (a changed index, a new stash entry); the user settings and the
Claude config keep their bytes and mtime.

## t4 — Add preflight_probe_cache (per-clone probe record, inputs key, lock and reservation)

**Files:** scripts/cplat/preflight_probe_cache.py
**Covers:** AC-297.6
**Goal:** at most one probe session per clone in 60 minutes, whose answer is reused while nothing changed.

**Implementation notes:**
- `Record`, `clone_key`, `inputs_key`, `reserve`, `settle` as in the design's "Probe record" section.
- `clone_key` from `git rev-parse --git-common-dir`, resolved, so the unit worktrees of one clone share a key.
- `inputs_key` hashes the commit, the four settings layer files (`preflight.layers`, imported inside the function),
  each probe's definition bytes, the flags and the commands. The caller has already put `<repo>` in place of the folder
  path in the flags.
- `reserve` holds `fcntl.flock` only while reading and writing; it waits for a live `running` record by polling every
  5 s for at most 330 s through a module-level `sleep` the tests replace. A dead pid's `running` record is dropped.
- `settle(clone, None)` removes this process's own `running` record only (same pid); records older than 60 minutes are
  dropped on every write. Atomic write: temporary file, then `os.replace`.

**Done when:** the AC-297.6 unit tests pass: a fresh pass and a fresh failure are returned; a record of 61 minutes is
ignored; a changed setting, definition, commit or flag changes the key while another folder path in the flags does
not; two reservations in a row give the second one the first's record; a dead pid's record is dropped.

## t5 — Carry probe passed on a refusal escalation and report probe_missed

**Files:** scripts/cplat/escalation_rules.py, scripts/cplat/runs.py, scripts/cplat/runs_report.py, tests/cplat/test_runs_report.py, tests/cplat/test_runs_report_unclassified.py
**Covers:** AC-297.8
**Goal:** the retro sees how many environment stops came after a passed probe.

**Implementation notes:**
- `escalation_rules.refusal(resolved, reason)` as in the design; a pure function, and `RULES` stays free of `platform`.
- `runs.finish`: after `res` is computed, copy `escalation["probe"]` and `escalation["probe_at"]` into
  `rec["escalation"]` when both are strings and `escalation_rules.refusal(res, reason)` is true; otherwise drop them.
- `runs_report.aggregate`: `out["probe_missed"]` after `out["build_paths"]`, before the optional `validation` and
  `parallel_ships` keys; count kept records with `kind == "headless"` and `escalation.probe == "passed"`.
- `render_text`: `environment stops after a passed probe: <n>` directly after the `Escalations per cause:` line.
- `test_runs_report.py` and `test_runs_report_unclassified.py`: extend the key-list assertions with `probe_missed` and
  add `AC-297.8 appends probe_missed` to their comments, as the earlier specs did.

**Done when:** the AC-297.8 acceptance tests pass (a refusal escalation keeps `probe`, a non-refusal drops it, the
count and the text line, the JSON integer), and every existing `test_runs_report*.py` and escalation-rules test is green.

## t8 — Document the subagent-probe category, --add-dir and the probe; add the changelog fragment

**Files:** docs/run-gates.md, docs/changelog.d/297-probe-subagent-commands-before-an.added.md
**Covers:** AC-297.3, AC-297.7
**Goal:** a person whose run stops on `subagent-probe` finds the cause and the fix, and knows what the probe costs.

**Implementation notes:**
- `docs/run-gates.md`, the category table: a `subagent-probe` row after `model-unreachable`: Claude Code refused an
  agent a command in its own worktree, an agent could not be started, or the probe did not finish in 300 s or USD 0.30.
  The fix is the one printed: the rule to add or remove in the named settings file, or the folder to pass with
  `cplat headless --add-dir`.
- Below the model-call paragraph, one paragraph on the probe: it runs after every other check, starts each
  shell-using agent in its own agent worktree and tries that role's commands; it is not in the budget, at most once per
  repo an hour; passed results are reused while nothing changed and a run with changed inputs goes on with the static
  checks only; the repo is left as it was; the commands and cost are under `preflight` in the run's log; the runs
  report prints `environment stops after a passed probe`. No spec numbers in the guide.
- The fragment in the style of the spec-207 one: a bold summary ending `(spec 297).`, then the week-52 stops it
  targets (9 stops in 4 findings after a passed preflight), the cap (300 s, USD 0.30, once per repo an hour) and the new
  `--add-dir` option.

**Done when:** `devbox run quality` (link check, `check-docs.py`) passes.

## t2 — Add preflight_session (prompt, argv, running the session with its limits, reading the stream) and keep its usage out of the run

**Files:** scripts/cplat/preflight_session.py, scripts/cplat/runs_usage.py
**Covers:** AC-297.2, AC-297.3, AC-297.5
**Goal:** cplat can start the probe session with the run's own flags, stop it at 300 s or USD 0.30, and tell from its
stream which command each agent was refused.

**Implementation notes:**
- `probe_model`, `prompt`, `argv`, `run`, `verdict` and the dataclasses exactly as the design's interfaces, prompt and
  "Running the session" sections. Set `REAL_RUN = run` at module end.
- `argv`: copy `session_argv`; replace the word after `-p`; replace the value after `--model`, or drop `--model` when
  the probe model is `None`, or insert it; insert `--max-budget-usd 0.30 --session-id <id>` right after the prompt,
  never at the end (`--allowedTools` takes every later word).
- `run` kills the whole process group at `LIMIT_S` and on any exception, `KeyboardInterrupt` included.
- `verdict`: refusal by `permission_denials` id or an error `tool_result` matching `REFUSAL`; a planned command with no
  matching Bash call in its agent is `not-tried`; an Agent call with an error result is `not-started`; the state rules
  of the design. Usage from the `result` message (zeros when absent).
- `permission_denials` is the primary signal; `REFUSAL` and `GUARD` only back it up for a text-only refusal. Write
  both as module constants with a comment naming the Claude Code texts they match, so a later text change is one edit.
- `runs_usage.for_run`: skip a found transcript whose `session_id` equals `rec["preflight"]["probe"]["session_id"]`.

**Done when:** the AC-297.2, AC-297.3 and AC-297.5 unit tests pass: the argv keeps every permission flag and the
order; a passing, a refused, a not-started, a not-tried, a budget-stopped and a timed-out stream each give the right
verdict; the process group is gone after the limit; a transcript of the probe session is not counted in the run's usage.

## t6 — Add preflight_subagents (the probe step, fixes, output lines, run-log section)

**Files:** scripts/cplat/preflight_subagents.py
**Covers:** AC-297.1, AC-297.2, AC-297.3, AC-297.4, AC-297.5, AC-297.6
**Goal:** one function runs the whole probe step and returns the failure, or lets the run go on, with every line and
log entry the spec asks for.

**Implementation notes:**
- `check(repo, command, specs, agents, run)` as the design's "The step" pseudocode. Print with `flush=True`.
- Fixes in the design's order 1 to 4, built from `preflight_rules._refusals(repo, run.deny)`,
  `preflight_rules._agent_rule`, `denyrules.refuses` and `preflight_rules._PATTERNS`; no `: ` inside a fix.
- The several-refusals detail: the first refusal's detail plus ` (+<k> more refused; see the run log)`; every refusal
  with its fix goes to `refusals` in the section.
- While the session runs, a SIGTERM handler raises `KeyboardInterrupt`; the old handler is restored in `finally`, after
  `clean_up` and `settle(clone, None)`.
- The run-log section merged into `preflight` as the design says (keep `model_calls`).

**Done when:** the AC-297.1 to AC-297.6 acceptance tests that call the step with the session seam pass: the `probe:`
lines and the section; the pass line; each refusal detail with its fix and the `(+k more refused…)` tail; the repo
unchanged after a pass, a refusal, a timeout and an interrupt; the limit detail; the offline detail without a record;
the cached pass, the cached failure without a new session, and the skipped line.

## t7 — Run the probe after AC-207.6 from preflight.check and headless; add --add-dir; seams for the tests

**Files:** scripts/cplat/preflight.py, scripts/cplat/headless.py, tests/cplat/conftest.py, tests/cplat/probe_stream.py, tests/cplat/units131_support.py, tests/cplat/seam178_world.py
**Covers:** AC-297.2, AC-297.3, AC-297.7, AC-297.8
**Goal:** every covered unattended run that starts role agents probes after its other checks passed, fails with the
existing outcome, and records a passed probe on a later refusal stop.

**Implementation notes:**
- `preflight.RunContext`: add `session_argv` and `session_env` with defaults (design); `from_env` leaves them empty.
- `preflight.check`: after the AC-207.6 call, for `/component:build`, `/component:ship` and `/system:ship`, call
  `preflight_subagents.check(repo, command, specs, agents[repo], run)` and wrap its `(category, detail)` in `Failure`.
  `check_repo` stays without a probe.
- `headless._main`: a repeatable `--add-dir` option whose resolved folders join `session_dirs` (and so every session's
  `--add-dir` and `RunContext.add_dirs`); build the `RunContext` with `session_argv=cmd` and
  `session_env=preflight.env(allow or [])`. Name the probe and `--add-dir` in the module docstring.
- `headless._main`'s `finally`: before `runlog.finish`, read `preflight.probe` of `runlog.active(rid)`; when its state is
  `passed` or `cached-passed`, add `probe` and `probe_at` to the escalation dict passed (`esc` or `rec_esc`).
- `tests/cplat/probe_stream.py`: `passing_lines(prompt) -> list[str]`, the stream of the design's seam (every command
  reached the shell, zero usage).
- `tests/cplat/conftest.py`: an autouse fixture that keeps `preflight_session.REAL_RUN` and replaces
  `preflight_session.run` with an `Outcome` built from `passing_lines`.
- `units131_support.py`, `seam178_world.py`: the fake `claude` answers an argv with `--max-budget-usd` with the same
  passing stream (inline or imported) and exit 0; nothing else changes.

**Done when:** the AC-297.7 acceptance tests pass (the probe only after the AC-207.6 call, the one-line failure, exit 1,
escalated with cause `environment`, the dispatch cause, 0 invocations and $0), the headless-level AC-297.2, AC-297.3
and AC-297.8 tests pass (the probe argv equals the run's with the four changes, `--add-dir` reaches sessions and probe,
`probe: passed` on a later refusal stop), and `devbox run test-fast` is green, so every existing preflight, headless,
dispatch and seam test still passes.
