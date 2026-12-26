---
spec_id: 264-a-caller-can-raise-a-hold-that-notifies
shape: platform
spec_hash: dcd2b5164616
summary: cplat dispatch hold raises a caller hold kept in the dispatcher's steering state; it shows as need kind hold in cplat needs/next, holds the item in dispatch plan/status, is notified once per item and reason through the dispatcher's notify state (routed like stuck unless notify.yaml sets hold), and is listed under Held in the digest
tasks:
  - id: t1
    title: Notification event hold, scoped notify pass with outcomes and a lock
    files: [scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_notify.py, tests/cplat/test_264_notify_unit.py]
    covers: [AC-264.3, AC-264.4, AC-264.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Dispatcher verdict held by a caller hold (held reason hold)
    files: [scripts/cplat/dispatch_ready.py, scripts/cplat/dispatch_view.py, tests/cplat/test_264_ready_unit.py]
    covers: [AC-264.2]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: cplat next shows hold items in the stopped group and adds waiting.entries
    files: [scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextquestions.py, scripts/cplat/nextcmd.py, tests/cplat/test_264_next_unit.py]
    covers: [AC-264.1]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: Caller hold state, need items, notify_hold and digest Held
    files: [scripts/cplat/dispatch_state.py, scripts/cplat/dispatch_hold.py, scripts/cplat/dispatch_notify.py, tests/cplat/test_264_dispatch_hold_unit.py]
    covers: [AC-264.3, AC-264.4, AC-264.5, AC-264.6, AC-264.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: The verb cplat dispatch hold and resume clearing a caller hold
    files: [scripts/cplat/dispatch.py, scripts/cplat/cplat.py, tests/cplat/test_264_hold_cli_unit.py]
    covers: [AC-264.1, AC-264.2, AC-264.3, AC-264.4, AC-264.5, AC-264.7]
    parallel_safe: true
    depends_on: [t4]
    done: true
  - id: t6
    title: cplat needs lists hold items in repo and system scope
    files: [scripts/cplat/needs.py, tests/cplat/test_264_needs_unit.py]
    covers: [AC-264.1, AC-264.5, AC-264.8]
    parallel_safe: true
    depends_on: [t4]
    done: true
  - id: t7
    title: Public JSON page, fixtures, dispatcher docs and changelog fragment
    files: [docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, docs/dispatch.md, docs/changelog.d/264-caller-hold.added.md]
    covers: [AC-264.8]
    parallel_safe: true
    depends_on: [t3, t5, t6]
    done: true
---

## t1 — Notification event hold, scoped notify pass with outcomes and a lock

**Files:** scripts/cplat/notify_config.py, scripts/cplat/notify.py, tests/cplat/test_notify.py, tests/cplat/test_264_notify_unit.py
**Covers:** AC-264.3, AC-264.4, AC-264.8
**Goal:** `notify.yaml` knows the event `hold`, routed like `stuck` unless the file sets a `hold` cell. `notify.process` can run limited to one id prefix, reports what happened per event, and never sends one event twice when two passes run at the same time (design.md, Contract, "Notifications").

**Implementation notes:**
- `notify_config`: add `hold` to `EVENTS`, `GITHUB_INSTANT` and `DESKTOP_INSTANT`. In `load()`, after `_apply_events`, when no `hold.<channel>` is in `cfg.explicit`, set `cfg.events["hold"] = dict(cfg.events["stuck"])`. A file without `hold` loads as before for every other event.
- `notify.events_of`: handle `hold` in the `triage`/`budget`/`stuck` branch. The title is `hold: #<N>` for an issue and `hold: <spec dir>` for a spec. The text is the item's `reason`, unchanged.
- `notify.process(..., scope=None) -> dict[str, dict]`. With `scope`, it handles only current events whose key starts with it, resolves only state records with that prefix, and skips the digest. Without `scope` it behaves as today.
- The result maps each handled key to `{"sent", "already", "quiet", "failed", "unconfigured"}`, as the contract defines. A failed channel stays unsent, so it is retried later. Existing callers ignore the result.
- Lock: hold `fcntl.flock` on `path.with_suffix(".lock")` from `load_state` to `save_state`.
- `tests/cplat/test_notify.py`: add `hold` to its `EVENTS` list (the Recommended preset test compares the set).
- Unit tests: the `hold` fallback (no `hold` cell, then a `hold` cell set); a scoped pass leaves other records alone and sends no digest; the outcome lists; a failed channel is retried on the next pass; the same key is not sent twice.

**Done when:** `devbox run test-fast -- tests/cplat/test_notify.py tests/cplat/test_264_notify_unit.py tests/cplat/test_dispatch_notify.py` passes, and the spec 264 acceptance tests of `notify.yaml` routing and loading (AC-264.3 routing, the AC-264.8 old `notify.yaml`) pass.

## t2 — Dispatcher verdict held by a caller hold (held reason hold)

**Files:** scripts/cplat/dispatch_ready.py, scripts/cplat/dispatch_view.py, tests/cplat/test_264_ready_unit.py
**Covers:** AC-264.2
**Goal:** a candidate whose key is in `steering.caller_holds` is held with reason `hold` and detail the caller's reason, before any other reason. `dispatch plan` and `dispatch status` show it as `held: <reason>` (design.md, Contract, "Dispatcher verdict").

**Implementation notes:**
- `REASONS` begins with `"hold"`. In `judge`, check `(state.get("steering") or {}).get("caller_holds") or {}` before `skipped`. Read the map with `.get`: t4 adds the key to `empty()`, and this task must work without it.
- `text(v)` gives `held: <detail>` for reason `hold`.
- `dispatch_view._held_text` and `render_plan` print `held: <detail>` for `hold`, as they do for `budget`. The JSON rows are unchanged in shape.
- A running unit's item is no candidate (existing `_skip_item`), so a running unit goes on. Add a unit test for it.
- Unit tests: a caller hold wins over `skipped`; an issue candidate and a spec candidate are both held; `text` and both renders give the exact `held: <reason>`.

**Done when:** `devbox run test-fast -- tests/cplat/test_264_ready_unit.py tests/cplat/test_dispatch_view.py` passes, and the spec 264 acceptance tests of AC-264.2 that write `steering.caller_holds` directly pass.

## t3 — cplat next shows hold items in the stopped group and adds waiting.entries

**Files:** scripts/cplat/nextstate.py, scripts/cplat/nextscreen.py, scripts/cplat/nextquestions.py, scripts/cplat/nextcmd.py, tests/cplat/test_264_next_unit.py
**Covers:** AC-264.1
**Goal:** a `hold` item in the state of `cplat next` is in the `stopped` group. The screen names the item and the reason, a question offers to clear the hold, and `--json` carries `waiting.entries` (design.md, Contract, "`cplat next`").

**Implementation notes:**
- `nextstate`: `GROUP_OF["hold"] = "stopped"`, add `hold` to `KINDS`, and give `what()` a `hold` branch: `_title_of(spec)` for a spec, `issue #<N>` for an issue.
- `nextscreen`: `_ALSO["hold"]`. The stopped heading counts holds apart from stopped runs. The per-item lines are `  ! <what>` and `    Held: <reason>`, with the reason as given and not passed through `plain()`. The "Your part" line covers holds only.
- `nextquestions`: `actions()` and `_stopped()` get the `hold` branch of the contract (header `Held`, options `Clear the hold` and Later).
- `nextcmd._print`: `doc["waiting"]["entries"] = [{"id", "kind", "object": item.get("object") or {}, "reason": item.get("reason") or "", "command": item.get("command")} for each shown item]`, in the order of `waiting.items`.
- Unit tests: build the state with a hand-made `hold` item (the shape of the contract's need item). Check the group, the screen lines, the question and `waiting.entries`. Then check that a state without holds gives the same screen as before.

**Done when:** `devbox run test-fast -- tests/cplat/test_264_next_unit.py` and the existing `cplat next` tests (`tests/cplat/test_192*.py`) pass, and `tests/cplat/test_json_outputs_contract.py` still passes.

## t4 — Caller hold state, need items, notify_hold and digest Held

**Files:** scripts/cplat/dispatch_state.py, scripts/cplat/dispatch_hold.py, scripts/cplat/dispatch_notify.py, tests/cplat/test_264_dispatch_hold_unit.py
**Covers:** AC-264.3, AC-264.4, AC-264.5, AC-264.6, AC-264.7
**Goal:** the library behind the verb. It covers the steering map `caller_holds`, validation, raise and clear, the `hold` need items, the scoped notification, and the digest's Held lines (design.md, Contract, "State", "Need item", "Notifications").

**Implementation notes:**
- `dispatch_state`: `"caller_holds": {}` in `empty()` steering. `set_caller_hold` keeps `since` for the same reason and takes a new UTC `since` for a new one. `clear_caller_hold` pops the key and drops the item from `last_cycle.held` in the same `update`. `resume_item` pops `caller_holds[key]` too.
- `dispatch_hold.validate(repo, item, reason | None) -> (key, spec_dir | None)` raises `PlatformError` (no hint) with the exact lines and order of the contract's table. It converts `ItemRefused` from `parse_form`, and finds the spec by `docs/specs/<NNN>-*`.
- `dispatch_hold.raise_hold(repo, item, reason) -> list[str]` and `clear(repo, slug, key) -> list[str]` return the output lines of the contract. A raise runs `dispatch_notify.notify_hold`. A clear runs the scoped pass with no current items.
- `dispatch_hold.items(slug)`, `items_for(slugs)` and `has_holds(slug)`: the need item exactly as the contract shows, with id `hold:<slug>:<key>:<sha256(reason + "\n" + since)[:12]>`.
- `dispatch_notify`: add `hold` to `KINDS` and `SYSTEM_KINDS`, add `notify_hold(repo, slug, key)`, and give the digest Held section the caller holds first, without duplicates or entries of a cleared hold.
- No GitHub call anywhere in this module (A9).
- Unit tests: each validation line; same reason, so one id and no second send; new reason, so a new id, one send and the old record resolved; clear, then the same reason, so it is sent again; a failed channel exits 0 with a `failed:` line and is retried on the next raise; quiet hours; no configured channel gives `nothing sent: …`; the digest Held lines before and after a clear.

**Done when:** `devbox run test-fast -- tests/cplat/test_264_dispatch_hold_unit.py tests/cplat/test_dispatch_notify.py tests/cplat/test_167_budget_inbox.py` passes, and the spec 264 acceptance tests of AC-264.4 and AC-264.6 that call the library pass.

## t5 — The verb cplat dispatch hold and resume clearing a caller hold

**Files:** scripts/cplat/dispatch.py, scripts/cplat/cplat.py, tests/cplat/test_264_hold_cli_unit.py
**Covers:** AC-264.1, AC-264.2, AC-264.3, AC-264.4, AC-264.5, AC-264.7
**Goal:** `cplat dispatch hold <item> (--reason <text> | --clear) [--repo DIR]`, with the output and exit codes of design.md, Contract, "Command". `cplat dispatch resume <item>` also clears a caller hold.

**Implementation notes:**
- Parser: verb `hold` with `item`, and a mutually exclusive required group `--reason TEXT` / `--clear`. It reads no policy file.
- `_hold(repo, item, reason, clear)` prints the lines of `dispatch_hold.raise_hold` / `clear` and returns 0. Validation errors propagate as `PlatformError`, which `cplat` prints as one `ERROR:` line, exit 1.
- `_resume(repo, item)`: after `dispatch_items.resolve`, call `dispatch_hold.clear(repo, slug, found.key)` before `ds.resume_item`, and keep its output lines as they are.
- Add `hold` to `INBOX_KINDS`, to the module docstring, and to the `cplat dispatch` line of `cplat.py`'s docstring.
- Unit tests through `dispatch.main`: raise, then raise again, then clear, then clear again (exit 0, `no caller hold on`); each AC-264.7 case exits 1 with one stderr line and no state; `resume <item>` removes the caller hold.

**Done when:** `devbox run test-fast -- tests/cplat/test_264_hold_cli_unit.py tests/cplat/test_193_verbs.py` passes, and the spec 264 acceptance tests of AC-264.2, AC-264.3, AC-264.4, AC-264.5 and AC-264.7 pass.

## t6 — cplat needs lists hold items in repo and system scope

**Files:** scripts/cplat/needs.py, tests/cplat/test_264_needs_unit.py
**Covers:** AC-264.1, AC-264.5, AC-264.8
**Goal:** `cplat needs` (and through it `cplat next`, `cplat dispatch inbox` and the dispatcher's notification pass) lists one `hold` item per caller hold, and nothing once it is cleared (design.md, Contract, "Need item").

**Implementation notes:**
- `collect_repo`: `items += dispatch_hold.items_for([slug])`. `_collect`: `items += dispatch_hold.items_for(repos)`.
- `_collect`: also fall back to `collect_repo` when there is no system and `dispatch_hold.has_holds(dispatch_state.slug_of(repo_dir))`.
- `render`: a `hold` item's line shows `<item>: <reason>`, where the item is `#<N>` or the spec directory.
- Module docstring: name the kind `hold`.
- Unit tests: repo scope with and without `.platform/dispatch.yml`; system scope lists a component repo's hold; the text line; every existing `stuck` field is unchanged.

**Done when:** `devbox run test-fast -- tests/cplat/test_264_needs_unit.py tests/cplat/test_124_needs.py tests/cplat/test_167_budget_inbox.py` passes, and the spec 264 acceptance tests of AC-264.1 and AC-264.5 pass.

## t7 — Public JSON page, fixtures, dispatcher docs and changelog fragment

**Files:** docs/JSON-OUTPUTS.md, tests/cplat/support_json_outputs.py, docs/dispatch.md, docs/changelog.d/264-caller-hold.added.md
**Covers:** AC-264.8
**Goal:** the page documents the kind `hold` and `waiting.entries` as additions. The contract check still holds every output to the page, and the dispatcher guide explains the verb, the held reason and the routing.

**Implementation notes:**
- `docs/JSON-OUTPUTS.md`, needs: the `items[].kind` meaning lists `hold` (a hold a caller raised with `cplat dispatch hold`). Next: the six `waiting.entries` rows of design.md, after `waiting.later`. Do not change any `Schema:` line, type or Null value. No spec numbers outside a closing `## Background`.
- `tests/cplat/support_json_outputs.py`: add a caller hold to the `cplat needs --json` fixture, so a `hold` item is checked. Check that the `cplat next --json` fixture reaches every `waiting.entries` row with a non-null value (it has a draft with a command); add an item if it does not.
- `docs/dispatch.md`: a row `hold` at the top of the held-reason table; a row `cplat dispatch hold <item> --reason <text> | --clear` in the verb table, saying it works without a policy file and notifies at once; in the notifications paragraph, the kind `hold`, notified in every repo, routed like `stuck` unless `notify.yaml` sets `events.hold`; `resume <item>` lifts it too.
- Changelog fragment (format in `docs/changelog.d/README.md`): any script or system can hold a dispatcher item with a reason; the owner is notified once per item and reason. Name the additions to `cplat needs --json` and `cplat next --json`.
- Run `uv run --with-requirements requirements-test.txt python scripts/check-docs.py docs/JSON-OUTPUTS.md docs/dispatch.md` and `python3 scripts/check-links.py`.

**Done when:** `devbox run test-fast -- tests/cplat/test_json_outputs_contract.py` passes, `cplat platform pr-check` passes its json-schema rule, the docs checks pass, and the spec 264 acceptance tests of AC-264.8 pass.
