---
spec_id: 300-open-stops-are-shown-and-asked-in-the
shape: platform
spec_hash: d17bc091d002
summary: The dispatcher cycle writes its open stops (with cause and questions) to a local record; stdlib SessionStart, UserPromptSubmit and SessionEnd hooks show new stops once per session with quoted reasons, commands and instructions, and cplat dispatch take gives one session a stop under a lease that ends with the session or after two hours
tasks:
  - id: t1
    title: Stdlib stop store with record read, resolved marks, takes and text cleaning
    files: [scripts/cplat/stops.py]
    covers: [AC-300.2, AC-300.5, AC-300.6, AC-300.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Notice text and the session hook entry
    files: [scripts/cplat/stopnotice.py, scripts/cplat/cplat.py]
    covers: [AC-300.1, AC-300.2, AC-300.3, AC-300.4, AC-300.5, AC-300.6, AC-300.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: The cycle records its stops with cause and questions
    files: [scripts/cplat/dispatch_stops.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_notify.py, docs/JSON-OUTPUTS.md]
    covers: [AC-300.1, AC-300.3, AC-300.4, AC-300.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: Resolving marks a stop at once; cplat dispatch take
    files: [scripts/cplat/dispatch_state.py, scripts/cplat/dispatch.py, docs/dispatch.md]
    covers: [AC-300.2, AC-300.4, AC-300.5]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: Hook entries, launcher fast path, plugin version and changelog
    files: [plugins/shared/hooks/hooks.json, plugins/shared/bin/cplat, plugins/shared/README.md, plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/300-open-stops-in-the-session.added.md]
    covers: [AC-300.1, AC-300.2, AC-300.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
---

# Plan — 300 Open stops are shown and asked in the Claude session

Levels: t1 → t2, t3, t4 (parallel; disjoint files) → t5. The contract is `design.md`, section Contract; each task copies
the parts it touches. `stops.py` and `stopnotice.py` are stdlib only and run on Python 3.9 (`from __future__ import
annotations`, no `match`, no `X | Y` at runtime), because the launcher runs them with `python3 -I`, as `taint.py`.

## t1 — Stdlib stop store with record read, resolved marks, takes and text cleaning

**Files:** scripts/cplat/stops.py
**Covers:** AC-300.2, AC-300.5, AC-300.6, AC-300.7
**Goal:** every file rule of design.md (record, `resolved.json`, `takes.json`, session files, lock) and the text rules
(`clean`, `quote`, `command_lines`) live in one stdlib module that the hook, the take verb, `dispatch_state` and the
record builder share.

**Implementation notes:**
- Start with `sys.path.insert(0, str(Path(__file__).resolve().parent))` like `taint.py`; no import of `core`, `dispatch_state` or any non-stdlib module.
- `base_dir(slug)` mirrors `dispatch_state.base` (`$XDG_STATE_HOME` or `~/.local/state`, `sdlc-foundry/dispatch/<owner>__<name>`); `RECORD = "stops.json"`, `STORE = "stops"`.
- `slug_from(cwd)`: walk up for `.git` (dir, or file with `gitdir:` plus `commondir`), read `[remote "origin"] url` from the common `config` with a small line parser, then the three URL forms of design.md; any failure returns None.
- `loop_running(slug)`: `loop.lock` missing → False; else a non-blocking `fcntl.flock` probe, released at once (same logic as `dispatch_state.loop_alive`).
- `read_record`: None for a missing, unreadable, non-dict, wrong-schema record, an `at` older than `FRESH_SECONDS` or more than 60 s in the future; keep only stops whose `key` matches `^(issue-\d+|spec-\d{3,})$`. `open_stops` drops those with `since <= resolved[key]` and sorts by `since`.
- `mark_resolved` and `take` write under `flock` on `<base>/stops/lock`, temp file plus `os.replace`; `mark_resolved` also drops every take of the key.
- `live_takes`: a take counts while `now - taken_at < LEASE_SECONDS`, its stop is in the given open stops, and its pid (from the take, filled from the session file) is alive or unknown (0, 1 or missing).
- `take(slug, key, session, now)`: returns `(exit, lines)` exactly as the take table and output block of design.md (the fence with a fresh `secrets.token_hex(8)` nonce; control characters other than newline and tab removed from the full texts); the same session again keeps `taken_at`.
- `release_session`: drops the session's takes, deletes its session file, removes session files older than 7 days.
- `clean(text, limit)`: remove CSI/OSC/other `ESC` sequences and the 8-bit CSI first, then replace `Cc`, `Cf`, `Zl`, `Zp` characters with a space, collapse whitespace, cut to `limit - 1` plus `…` when longer than `limit`. `quote(text, nonce)` → `[stop-data <nonce>] <text> [end stop-data <nonce>]`.
- `command_lines(stop)`: technical → `cplat dispatch resume <key>`; question → `cplat dispatch answer <key> --answer "<text>"`, plus ` --question <k>` per open keyed question (one line each).

**Done when:** the acceptance tests of AC-300.5 and AC-300.6 that call `stops` directly pass, and the AC-300.2/AC-300.7
cases about resolved marks and record age that call `stops.open_stops` pass.

## t2 — Notice text and the session hook entry

**Files:** scripts/cplat/stopnotice.py, scripts/cplat/cplat.py
**Covers:** AC-300.1, AC-300.2, AC-300.3, AC-300.4, AC-300.5, AC-300.6, AC-300.7
**Goal:** `cplat stops hook` reads the hook event on stdin and prints the notice of design.md once per stop and session,
or nothing, always exit 0.

**Implementation notes:**
- Stdlib only, `sys.path.insert` as in t1; import `stops` inside the guarded `main`, so an import failure also prints nothing.
- `main(["hook"])`: read the event; unknown `hook_event_name`, `CPLAT_UNIT`, `CPLAT_HEADLESS=1`, `CLAUDE_CODE_ENTRYPOINT` starting with `sdk`, an `agent_id` key, an invalid `session_id` → return 0 silently. Then `slug_from(cwd)` and the base dir must exist.
- `SessionEnd` → `stops.release_session`, no output. Otherwise: `open_stops` (None → return), `loop_running` (False → return), read the session file, compute new/taken/shown as design.md "What the hook shows", list at most `LIST_MAX`.
- `render(...)` builds exactly the notice text of design.md (header, data note, numbered stops, taken line, `and <m> more`, the instruction lines only for kinds among listed free stops); the nonce is `secrets.token_hex(6)`, drawn again while any shown reason contains it.
- Write the session file (`pid = os.getppid()`, `listed`, `taken_seen`) before printing; print one JSON line with `systemMessage` and `hookSpecificOutput` (`hookEventName` from the event, `additionalContext`).
- Wrap everything in `try/except Exception: return 0`; never write to stderr.
- `cplat.py`: `PLUMBING["stops"] = "stopnotice"` and the docstring line `cplat stops hook   the session hook that shows dispatcher stops (spec 300)`.

**Done when:** the AC-300.1 to AC-300.7 acceptance tests that run `stopnotice.main(["hook"])` or `python3 -I
scripts/cplat/stopnotice.py hook` against a prepared state directory (record, resolved and takes files written by the
test) pass, including the 100 ms median timing of AC-300.7 on the script, and `cplat quiet test-fast --
tests/cplat/test_nouns_114.py` passes.

## t3 — The cycle records its stops with cause and questions

**Files:** scripts/cplat/dispatch_stops.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, scripts/cplat/dispatch_notify.py, docs/JSON-OUTPUTS.md
**Covers:** AC-300.1, AC-300.3, AC-300.4, AC-300.7
**Goal:** after each cycle `<base>/stops.json` holds exactly the open dispatcher stops of design.md, with a stable id, cause,
technical flag, raw reason and questions, and only when the needs were really read.

**Implementation notes:**
- `dispatch_notify.stuck_need`: add `"cause": cause` inside `consequence` only (no top-level `cause`, so the `needs.render` text stays).
- `dispatch_cycle._record_needs`: add `cause` (item `cause`, else `consequence.cause`) and `questions` (`[{key, answered}]`) to a row only when present; then call `dispatch_stops.record(repo, slug, inbox)` in `run_cycle` inside the existing `try`, after `_record_needs`.
- `dispatch_view._need_row`: carry `cause` (`cause`, else `consequence.cause`) and `questions` when present; `_needs_you` keeps them; rows without a cause stay as they are.
- `dispatch_stops.build(repo, slug, inbox)`: rows from `dispatch_view._needs_you(slug, cycle, held)` of the fresh state; keep the rows that are stops (design.md "What is a stop"), key via `dispatch_state.parse_item` (skip on `ItemRefused`); join the local unit file (`dispatch_state.read_unit(worktree_path(slug, key))`) or the newest escalated claim record (`dispatch_claims.records`).
- Per stop: `since` from the unit's `ended_at` (naive → local → UTC Z), cause precedence and `technical` as design.md, reason from the row (else the unit), cut at 4,000; questions from the inbox item's `questions` (frozen need: `text` from its other string fields) and from `dispatch_answer._stop_state(worktree)` keyed questions minus the unit's `answers`, each text cut at 8,000.
- `record(...)`: return without writing when the inbox `unavailable` names `runs`; else `dispatch_state.write_json(base/"stops.json", {"schema": 1, "repo": slug, "at": <inbox read_at as UTC Z, else now>, "stops": [...]})`.
- `docs/JSON-OUTPUTS.md`: row `| \`needs_you[].cause\` | string | absent | The cause class of the stop, when one is known. |` under `cplat dispatch status --json`.

**Done when:** the acceptance tests of AC-300.1, AC-300.3 and AC-300.4 that run a cycle and read `stops.json` pass, the
AC-300.7 case "needs older than the cycle" passes, and `cplat quiet test-fast -- tests/cplat/test_dispatch_cycle_waiting.py
tests/cplat/test_dispatch_status_doc.py tests/cplat/test_272_status_view.py tests/cplat/test_dispatch_notify.py
tests/cplat/test_263_json_outputs_acceptance.py` passes.

## t4 — Resolving marks a stop at once; cplat dispatch take

**Files:** scripts/cplat/dispatch_state.py, scripts/cplat/dispatch.py, docs/dispatch.md
**Covers:** AC-300.2, AC-300.4, AC-300.5
**Goal:** an answered, resumed or skipped stop is hidden from that moment on, and `cplat dispatch take` gives exactly one
session a stop and prints its full question.

**Implementation notes:**
- `dispatch_state.resume_item` and `dispatch_state.skip`: after the state update call `stops.mark_resolved(slug, key)` inside `try/except Exception` with one stderr line, so a failed mark never fails the verb.
- `dispatch.py`: verb `take` with `item` and `--session` (required); `_take` uses `ds.parse_item` (bare number refused, exit 2 through `ItemRefused`), then `stops.take(slug, key, session, now)`, prints the stdout lines, errors to stderr as `ERROR: …`, returns its exit code. No `dispatch_policy.load` (a repo without a policy file can still take). Add the verb to the module docstring.
- `docs/dispatch.md`: a section "Stops in your Claude session" (what is shown and when, the take lease of two hours, that answering stays the person's, that headless runs and other repos see nothing) and the row `cplat dispatch take <item> --session <id>` in the command table; reader-page style.

**Done when:** the AC-300.2 acceptance tests that answer, resume or skip and then read `stops.open_stops` pass, the
AC-300.5 tests that run `cplat dispatch take` from two sessions pass, and `cplat quiet test-fast --
tests/cplat/test_193_verbs.py tests/cplat/test_175_steering_items.py tests/cplat/test_173_docs.py` passes.

## t5 — Hook entries, launcher fast path, plugin version and changelog

**Files:** plugins/shared/hooks/hooks.json, plugins/shared/bin/cplat, plugins/shared/README.md, plugins/shared/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/300-open-stops-in-the-session.added.md
**Covers:** AC-300.1, AC-300.2, AC-300.7
**Goal:** every interactive session of a plugin user runs the stop hook on start, on each message and at its end, fast
and without network.

**Implementation notes:**
- `hooks.json`: a fourth `SessionStart` entry (after the existing three), a new `UserPromptSubmit` and a new `SessionEnd` event, each with command `[ -z "$CPLAT_UNIT" ] && [ "$CPLAT_HEADLESS" != 1 ] && [ -d "${XDG_STATE_HOME:-$HOME/.local/state}/sdlc-foundry/dispatch" ] || exit 0; exec "${CLAUDE_PLUGIN_ROOT}/bin/cplat" stops hook`, `timeout` 5, a `statusMessage` naming spec 300.
- `bin/cplat`: for `stops hook`, exit 0 in the `CPLAT_REF` and `main` branches before any fetch; after the root is resolved exec `python3 -I "$root/scripts/cplat/stopnotice.py" hook`, and exit 0 when `python3` is missing. Extend the header comment next to the spec-285 fast-path note.
- `plugins/shared/README.md`: the three hook entries in its hooks list.
- Version: shared `2.3.1` → `2.4.0` in `plugin.json` and `marketplace.json`.
- Fragment `300-open-stops-in-the-session.added.md`: bold one-sentence summary ending in the pull request number `(#<PR>).`, then what the session now shows and asks, `cplat dispatch take`, and "Update the plugins (`/plugin marketplace update`)".
- Run `devbox run validate`.

**Done when:** the AC-300.1, AC-300.2 and AC-300.7 acceptance tests that read `hooks.json` or run `bin/cplat stops hook`
pass (timing through the launcher included), and `devbox run validate` and `cplat quiet test-fast -- tests/cplat/test_285_taint.py
tests/cplat/test_202_wait_detach.py tests/cplat/test_293_ghaccess.py` pass.
