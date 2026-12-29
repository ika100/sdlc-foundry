---
spec_id: 285-a-session-that-read-a-secret-cannot
shape: platform
spec_hash: e248f9d69aa9
summary: A PreToolUse hook taints a session per id when it reads secret material and then refuses every publishing call (gh writes, git push, curl/wget off loopback, WebFetch, WebSearch, MCP, publishing cplat verbs) until a person runs cplat taint clear; unattended runs escalate with cause decision; fixture sequences replay in CI
tasks:
  - id: t1
    title: Taint, publish and guard rules with their samples and import-time self-check
    files: [scripts/cplat/taintrules.py, scripts/cplat/denyrules.py]
    covers: [AC-285.1, AC-285.2, AC-285.3, AC-285.4, AC-285.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Taint store, decision, hook entry and cplat taint status|clear
    files: [scripts/cplat/taint.py, scripts/cplat/cplat.py]
    covers: [AC-285.1, AC-285.2, AC-285.3, AC-285.4, AC-285.5, AC-285.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Fixture replay with failure lines and per-call timing
    files: [scripts/cplat/taint_replay.py]
    covers: [AC-285.8]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: Hook entry, launcher fast path, versions, guides and changelog
    files: [plugins/shared/hooks/hooks.json, plugins/shared/bin/cplat, plugins/shared/README.md, plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/unattended-delivery.md, docs/changelog.d/285-secret-read-blocks-publishing.added.md]
    covers: [AC-285.1, AC-285.2, AC-285.6]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t5
    title: Unattended runs escalate a publish refusal with cause decision
    files: [scripts/cplat/headless.py, scripts/cplat/supervisor.py]
    covers: [AC-285.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 285 A session that read a secret cannot publish

Levels: t1 → t2 → t3, t4, t5 (parallel; disjoint files). The contract is `design.md`, section Contract; each task copies
the parts it touches. `taintrules.py`, `taint.py` and `taint_replay.py` are stdlib only and run on Python 3.9
(`from __future__ import annotations`, no `match`, no `X | Y` at runtime).

## t1 — Taint, publish and guard rules with their samples and import-time self-check

**Files:** scripts/cplat/taintrules.py, scripts/cplat/denyrules.py
**Covers:** AC-285.1, AC-285.2, AC-285.3, AC-285.4, AC-285.6
**Goal:** `taints`, `publishes` and `guards` classify every tool call exactly as design.md's tables say, the four spec
samples are module constants, and a wrong classification fails at import.

**Implementation notes:**
- `denyrules.py`: add `candidates = _candidates` (public name) and nothing else; `test_206_deny_rules.py` stays green.
- `_bash_parts(command)`: `denyrules.candidates(command)` plus the contents of `$( … )`, backticks and the parts around a single `&`, each again through `candidates`; words by `shlex.split` with a `str.split` fallback on `ValueError`.
- File patterns and command patterns as design.md's tables; the recorded `pattern` is the table's name.
- `publishes`: the per-tool rules of the publish table (git global options; `gh` read-verb allowlist; `gh api` method/field/mutation rule; curl/wget host, body and method rule; `cplat` allowlist; the fixed command list; WebFetch, WebSearch, `mcp__*`). Return the label, never the argument text.
- `guards`: `cplat taint clear*` in any part, `cplat-taint` anywhere in a Bash command, Write/Edit/MultiEdit/NotebookEdit path containing `/cplat-taint/`.
- `MUST_TAINT`, `MUST_NOT_TAINT`, `MUST_REFUSE`, `MUST_ALLOW` as `(tool_name, tool_input)` tuples, exactly the spec's samples (Read/Grep/Bash forms for each file of AC-285.1; the curl loopback sample as `curl http://127.0.0.1:8080/health` and `curl http://app.localhost/`; Read `src/app.py`).
- `problem()` and `_self_check()` (raises `AssertionError(problem())`), called at module end like `preflight._self_check`.

**Done when:** the AC-285.1 to AC-285.4 and AC-285.6 acceptance tests that call `taintrules` directly pass, and
`cplat quiet test-fast -- tests/cplat/test_206_deny_rules.py tests/cplat/test_184_allowlist.py` passes.

## t2 — Taint store, decision, hook entry and cplat taint status|clear

**Files:** scripts/cplat/taint.py, scripts/cplat/cplat.py
**Covers:** AC-285.1, AC-285.2, AC-285.3, AC-285.4, AC-285.5, AC-285.6
**Goal:** `decide` applies guard → taint → publish in that order against the per-session record, `refusal` reads the
last publish refusal, `cplat taint hook` speaks the hook I/O of design.md, and `cplat taint status|clear` print exactly
the contract's lines.

**Implementation notes:**
- `taint.py` starts with `sys.path.insert(0, str(Path(__file__).resolve().parent))`, because the launcher runs it with `python3 -I` (no script dir on the path); it imports `taintrules` lazily inside `decide`/the hook so an import or self-check failure reaches the fail-closed path.
- `store_dir(cwd)`: walk up for `.git`; a directory is the git dir, a file's `gitdir:` plus its `commondir` file gives the common dir; no `git` subprocess. XDG fallback outside a repo.
- Record reads: missing → not tainted; unreadable, unparsable or invalid session id → "unreadable" (publish refused, pattern `unreadable taint record`, file mtime).
- Writes via temp file + `os.replace`; `<sid>.refused.json` only for publish refusals.
- Hook: `main(["hook"])` reads stdin JSON, calls `decide(event, store_dir(cwd), clock())`, prints the deny JSON (with `continue: false` and `stopReason` for a publish refusal under `CPLAT_HEADLESS=1`), exit 0. Any exception: deny only when the tool can publish (Bash, WebFetch, WebSearch, `mcp__*`) and a record file for the session exists, message with `taint check failed`; else allow.
- `status` / `clear <sid>|--all` with `--repo-dir`; `clear` under `CLAUDECODE=1` prints the guard message to stderr, exit 2.
- `cplat.py`: `PLUMBING["taint"] = "taint"` and the docstring lines `cplat taint status | clear <session-id>|--all   sessions that read secret material; only a person clears them (spec 285)`.

**Done when:** the AC-285.1 to AC-285.6 acceptance tests that drive `taint.decide`, `taint.main` and `cplat taint`
pass, and `cplat quiet test-fast -- tests/cplat/test_nouns_114.py tests/cplat/test_budget.py` passes.

## t3 — Fixture replay with failure lines and per-call timing

**Files:** scripts/cplat/taint_replay.py
**Covers:** AC-285.8
**Goal:** `replay` and `replay_dir` run fixture sequences against `taint.decide` (and the person's `clear`/`status`
outside the agent) and return the contract's failure lines and the median decision time.

**Implementation notes:**
- One fresh store directory per fixture (`store_root/<fixture file stem>`); session ids default `s1`, a step's `session` switches it.
- Tool-call steps: build the hook event `{session_id, cwd, tool_name, tool_input}`, time only `decide` with `time.perf_counter`, compare `allow` and `tainted_after` (and `message` when given).
- Action steps: `corrupt` writes `{not json` into the current session's record; `clear`/`status` call `taint.main` with `CLAUDECODE` removed from the environment and capture stdout; compare `output` and `tainted`.
- Failure lines exactly as design.md; a fixture with `"gap": true` is replayed like any other (its expectations state today's behaviour).
- No CLI: the acceptance test calls `replay_dir(Path("tests/cplat/fixtures/taint"), tmp_path)`.

**Done when:** the AC-285.8 acceptance tests pass (every fixture replays with no failure, a changed expectation
produces the exact failure line, median ≤ 100 ms).

## t4 — Hook entry, launcher fast path, versions, guides and changelog

**Files:** plugins/shared/hooks/hooks.json, plugins/shared/bin/cplat, plugins/shared/README.md, plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/unattended-delivery.md, docs/changelog.d/285-secret-read-blocks-publishing.added.md
**Covers:** AC-285.1, AC-285.2, AC-285.6
**Goal:** every Claude Code session with the shared plugin runs the taint hook on the matched tools, fast, and users
read what taints, what is refused and how a person clears it.

**Implementation notes:**
- `hooks.json`: append the design.md entry as the second `PreToolUse` element; the `Task|Agent` budget entry stays first (`test_budget.py` reads `[0]`, `test_state_per_worktree.py` the gate commands).
- `bin/cplat`: after root resolution and before the uv exec, `if [ "${1:-}" = taint ] && [ "${2:-}" = hook ] && command -v python3 >/dev/null 2>&1; then exec python3 -I "$root/scripts/cplat/taint.py" hook; fi`; update the header comment.
- `README.md` Hooks section: one bullet for the taint hook; the commands table: `cplat taint status|clear`.
- Shared plugin minor bump `2.0.0` → `2.1.0` in `plugin.json` and `marketplace.json`.
- `docs/unattended-delivery.md`: a section "A session that read a secret": what taints (both lists in short), what is refused while tainted, the refusal message, `cplat taint status`/`clear` in your own terminal, the unattended escalation (cause `decision`), and the known gaps (`sh -c`, scripts, full paths, file arguments in an untainted session). No spec numbers in the guide.
- Changelog fragment per `docs/changelog.d/README.md` (`added`), with "Update the plugins (`/plugin marketplace update`)".

**Done when:** `devbox run validate` passes, `cplat platform pr-check` reports no version or fragment problem, the
acceptance tests that read `hooks.json` pass, and `cplat quiet test-fast -- tests/cplat/test_budget.py
tests/cplat/test_state_per_worktree.py tests/cplat/test_plugins_114.py` passes.

## t5 — Unattended runs escalate a publish refusal with cause decision

**Files:** scripts/cplat/headless.py, scripts/cplat/supervisor.py
**Covers:** AC-285.7
**Goal:** a unit, ship, build or system ship session that was refused a publish ends the run escalated with cause
`decision` and reason `secret read, publish refused: <command>`, and no further session starts.

**Implementation notes:**
- `headless.REFUSED = "secret read, publish refused: "`; `taint_escalate(repo, reason)`: an open system ship (`appship_state.load_state(repo)` not done, not escalated) → `appship_state.escalate(repo, reason, "decision", keep_cause=True)`; else `escalate(repo, reason, "decision")`.
- `stop_of`: a result starting with `REFUSED` → `("escalated", "escalated")`, before the generic branches.
- `_main` finally: a result starting with `REFUSED` → `esc = {"reason": result, "cause": "decision"}` next to the existing `no progress` line; the dispatcher result gets the same cause.
- `_drive`: after the `LOOPED` check, `r = taint.refusal(repo, sid)`; when set: `taint_escalate`, `state["cause"] = "decision"`, `finish(...)` with `EXIT_STOPPED`.
- `supervisor.drive`: after the `LOOPED` check and before `usagelimit.detect`, the same check; `units.end_session(..., paused=True)`, `_summary(... f"escalated: {result}")`, `end(result, h.EXIT_STOPPED)`.
- Import `taint` lazily inside the functions (stdlib, cheap); a refusal read error counts as no refusal.

**Done when:** the AC-285.7 acceptance tests pass, and `cplat quiet test-fast -- tests/cplat/test_headless_131.py
tests/cplat/test_supervisor_131.py` (the supervisor and headless tests `devbox run test-fast` selects) passes.
