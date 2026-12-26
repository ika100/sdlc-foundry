# Design — 264 A caller can raise a hold that notifies the owner

## Decisions

- **The command is `cplat dispatch hold <item> --reason <text>`, cleared with `cplat dispatch hold <item> --clear`.** A caller hold is dispatcher steering, next to `skip` and `resume`. A top-level `cplat hold` would sit beside `cplat platform hold` (the release hold of spec 198) and mean something else. Unlike the other dispatch verbs it reads no policy file: it works in any platform repo, with or without `.platform/dispatch.yml` (A1).
- **Caller holds live in their own steering map, `steering.caller_holds`, not in `steering.holds`.** `holds` belongs to the dispatcher's own `needs-decision` and `stuck` holds, and `ds.hold()` overwrites its key. A separate map means a dispatcher hold never replaces a caller hold, and the other way round. `cplat dispatch resume <item>` lifts both (A5).
- **The `hold` need is built from the steering state when the needs are read, never written to `needs.json`.** `write_needs` rewrites that file every cycle and keeps only `stuck` items. Building the need from the state gives one source of truth: a clear removes the need at once, with or without a dispatcher.
- **The need id carries the reason and the time the hold began:** `hold:<owner/name>:<key>:<sha256(reason + "\n" + since)[:12]>`. The notify state dedups by id. So the same hold raised again keeps its id and is not sent again (AC-264.4). A new reason gets a new `since` and a new id, so it is sent once, and the old id is resolved. After a clear, the same reason gets a new `since`, so it is sent again (AC-264.5). The notify state never needs editing.
- **The command notifies through `notify.process` with the dispatcher's notify state (`dispatch_notify.notify_path`), limited to the item's id prefix (`scope`).** Quiet hours, dedup and retry are then the same as for the dispatcher's own needs (A7). The scope keeps a pass from the command from resolving or sending anything else, and the daily digest is skipped. `process` now returns what happened per event (sent, already sent, held for quiet hours, failed, not configured) so the command can report it (AC-264.3). A file lock on the notify state stops the command and a dispatcher pass from both sending one event.
- **`hold` routing falls back to `stuck` as a whole event.** When `notify.yaml` sets no `events.hold.*` cell, `hold` copies the four cells of `stuck` after the file is applied. When the file sets any `hold` cell, `hold` starts from the Recommended preset (the same cells as `stuck`'s preset) and the file's cells apply on top, like every other event. A `notify.yaml` from before this spec still loads unchanged (AC-264.8).
- **The `hold` kind is notified in every repo, linked to a system or not:** `SYSTEM_KINDS` gains it, as the note for the architect asks. The console notifier (`cplat ui notify`, `CONSOLE_KINDS`) does not send it, so nothing is sent twice.
- **`cplat next --json` gains `waiting.entries`**, an addition under spec 263's rules. Without it the item's object, reason and command show only inside `questions`, which the page marks opaque, so a tool could not rely on them (AC-264.1). In `cplat next` a hold is in the `stopped` group, the first group shown.
- **`cplat needs` in a repo without a system now takes the repo scope when the repo has a caller hold,** as well as when it has `.platform/dispatch.yml`. Without this, AC-264.1 would fail in a platform repo that has no dispatcher policy.
- **Validation errors exit 1 as a `PlatformError` without a hint,** so the error is one line (AC-264.7). The `ItemRefused` that the other dispatch verbs raise exits 2, so the hold verb converts it. A bare number (`42`) is refused: it could be a spec or an issue, and telling them apart would need GitHub (A9).
- **An issue is named `issue-<N>` in the clearing command,** never `#<N>`. In a shell, `#` starts a comment.
- The ADR for this decision outlives the feature. Other systems operate an instance through this public command and the `hold` kind. Because this agent ran without a shell, the orchestrator creates it with: `cplat adr add caller-holds --decision "Any caller holds a dispatcher item with cplat dispatch hold; the hold is steering state that cplat needs reads as kind hold, notified through the dispatcher's notify state and routed like stuck unless notify.yaml sets hold"`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_hold.py` | validate, raise, clear; the `hold` need items; the command's report lines | new |
| `scripts/cplat/dispatch_state.py` | `steering.caller_holds`; `set_caller_hold`, `clear_caller_hold`; `resume_item` lifts it too | changed |
| `scripts/cplat/dispatch_notify.py` | `hold` in `KINDS`/`SYSTEM_KINDS`; `notify_hold`; digest Held from caller holds | changed |
| `scripts/cplat/notify.py` | `events_of` for `hold`; `process(scope=…)` returns outcomes; lock | changed |
| `scripts/cplat/notify_config.py` | event `hold`, preset, fallback to `stuck` | changed |
| `scripts/cplat/dispatch_ready.py`, `dispatch_view.py` | held reason `hold` shown as `held: <reason>` | changed |
| `scripts/cplat/dispatch.py`, `cplat.py` | verb `hold`; `INBOX_KINDS`; `resume <item>` clears through `dispatch_hold` | changed |
| `scripts/cplat/needs.py` | `hold` items in repo and system scope; repo-scope fallback; text line | changed |
| `scripts/cplat/nextstate.py`, `nextscreen.py`, `nextquestions.py`, `nextcmd.py` | `hold` in group `stopped`; screen, question, `waiting.entries` | changed |
| `docs/JSON-OUTPUTS.md`, `docs/dispatch.md` | the addition; the verb, held reason and routing | changed |

## Contract

### Command

```
cplat dispatch hold <item> --reason <text> [--repo DIR]
cplat dispatch hold <item> --clear [--repo DIR]
```

`<item>`: `#<N>` or `issue-<N>` (an issue, not checked on GitHub), or `spec-<N>`, `<NNN>` or `<NNN>-<slug>` (a spec; a directory `docs/specs/<NNN>-*` must exist in the repo). The key is `issue-<N>` or `spec-<NNN>`, as `dispatch_state.parse_item` gives it. The item is shown as `dispatch_state.item_of(key)` (`#42`, `spec-042`). `--reason` and `--clear` are mutually exclusive, and one of them is required. A usage error exits 1, as every dispatch verb does.

**Checks, in this order** (each failure prints `ERROR: <line>` on stderr, exits 1, writes no state and sends nothing):

| Problem | Line |
|---|---|
| `--repo` resolves no shape (`shapecmd.resolve` is None) | `<dir> is no platform repo (no shape declared or detected)` |
| item form refused | `'<text>' is not an item: write #<N> or issue-<N> for an issue, or spec-<N>, <NNN> or <NNN>-<slug> for a spec` |
| bare number | `<N> is a bare number: write spec-<N> or #<N>` |
| spec directory missing (raise only) | `spec <NNN> does not exist in <dir>` |
| reason empty or only white space | `the reason is empty` |
| reason contains a line break | `the reason must be one line` |
| reason longer than 500 characters | `the reason is <n> characters long; at most 500 are allowed` |

The reason is stored exactly as given, with no stripping (AC-264.1).

**Raise output** (stdout, exit 0):

```
held: <item> (reason: <reason>)
notified: <channel>, <channel>                  # channels sent now
already notified: <channel>, <channel>          # the same hold was sent before
quiet hours: <channel>, <channel> wait for the digest
failed: <channel>: <first line of the error>    # one line per failed channel
nothing sent: no channel is configured for hold # none of the four lines above applies
Undo: cplat dispatch hold <key> --clear
```

Lines with nothing to say are left out. `failed:` never changes the exit code (A8).

**Clear output** (exit 0): `cleared: <item>` or `no caller hold on <item>`. A clear also takes the item out of `last_cycle.held` (`ds.drop_held`) and runs the scoped notify pass. That pass resolves the hold's notifications (closes its `notify` issue, withdraws a Linux desktop notification) and sends nothing (AC-264.5).

`cplat dispatch resume <item>` calls the same clear before its existing work, and prints its existing lines.

### State (`dispatch_state`)

```python
# steering.caller_holds: {key: {"reason": str, "since": "YYYY-MM-DDTHH:MM:SSZ", "spec": str | None}}
def set_caller_hold(slug, key, reason, spec) -> tuple[dict, str]   # (entry, "new" | "same" | "replaced"); "same" keeps since
def clear_caller_hold(slug, key) -> dict | None                    # the removed entry; also drops the item from last_cycle.held
def resume_item(slug, key)                                         # also pops caller_holds[key]
```

`empty()` gains `"caller_holds": {}` in `steering`, and `_complete` fills it for older files. `spec` is the spec directory name (`042-some-slug`), or None for an issue.

### Need item (`dispatch_hold.items(slug) -> list[dict]`, `items_for(slugs)`, `has_holds(slug) -> bool`)

```json
{"id": "hold:acme/shop-api:spec-042:3f9c2a71b0de", "kind": "hold", "stage": "Build",
 "object": {"type": "spec", "repo": "acme/shop-api", "spec": "042-some-slug", "run_id": null, "issue": null,
            "component": null, "version": null, "pr": null, "url": null},
 "since": "2026-12-21T10:00:00Z", "reason": "<caller's reason as given>",
 "command": "cplat dispatch hold spec-042 --clear", "cwd_repo": "acme/shop-api",
 "consequence": null, "way_back": null}
```

An issue item has `"type": "issue"`, `"spec": null`, `"issue": 42` and the command `cplat dispatch hold issue-42 --clear`. Every field of the needs page keeps its type and null rule (AC-264.8).

- `cplat needs` (`collect_repo` and `_collect`): adds `items_for([slug])` or `items_for(repos)`. `_collect` falls back to `collect_repo` when there is no system and either `.platform/dispatch.yml` exists or `has_holds(slug_of(repo))` is true. Text line of a `hold` item: `hold       Build    <item>: <reason>  [<command>]`.
- `cplat dispatch inbox`, the dispatcher inbox, and the notification pass: `hold` joins `INBOX_KINDS`, `dispatch_notify.KINDS` and `SYSTEM_KINDS`.

### Notifications (`notify`, `notify_config`, `dispatch_notify`)

```python
notify_config.EVENTS += ("hold",); GITHUB_INSTANT += ("hold",); DESKTOP_INSTANT += ("hold",)
# load(): after _apply_events, if no "hold.<channel>" in cfg.explicit: cfg.events["hold"] = dict(cfg.events["stuck"])

notify.process(cfg, doc, path, *, kinds=CONSOLE_KINDS, digest=None, every_day=None, scope: str | None = None)
    -> dict[str, dict]   # event key -> {"sent": [ch], "already": [ch], "quiet": [ch], "failed": {ch: str}, "unconfigured": [ch]}
# scope: only current events whose key starts with scope are handled; only state records with that prefix are resolved;
#        no digest. The whole pass holds an flock on path.with_suffix(".lock").
# events_of: kind "hold" -> {"event": "hold", "title": "hold: <#N | spec dir>", "text": reason, "repo": object.repo, ...}

dispatch_notify.notify_hold(repo, slug, key) -> dict    # process(load(), {"needs": {"items": items(slug)}}, notify_path(slug),
                                                        #   kinds=("hold",), scope=f"hold:{slug}:{key}:")[id] or {}
```

The keys of `process`'s result:
- `already`: a channel whose `sent` record already exists.
- `quiet`: a channel held now for quiet hours (`ref: held`).
- `unconfigured`: `_deliver` returned None, for example Slack without a webhook or e-mail without a host.
- `failed`: `_deliver` raised. The channel stays unsent, so the next raise or the next dispatcher pass retries it (AC-264.3).

**Digest Held** (`dispatch_notify._sections`): one line `<item>: <reason>` per caller hold in the state, then the `last_cycle.held` lines, leaving out items with a caller hold and entries of reason `hold` (AC-264.6).

### Dispatcher verdict (`dispatch_ready`, `dispatch_view`)

`REASONS` begins with `"hold"`. `judge` checks `steering.caller_holds` before `skipped`: `_held(v, "hold", entry["reason"])`. `text(v)` gives `held: <reason>` for `hold`. `dispatch_view` shows `held: <detail>` for reason `hold` in the status and plan text, as it does for `budget`. The JSON rows stay `{"item", "reason": "hold", "detail": <reason>}` (AC-264.2). An item with a running unit is no candidate, so a running unit goes on (A11).

### `cplat next`

`nextstate`: `GROUP_OF["hold"] = "stopped"`, and `hold` joins `KINDS`. `what()` of a hold is the spec title (`_title_of`) or `issue #<N>`. `nextscreen`: the stopped group counts holds apart (`<n> item(s) held and wait for you.`) and shows `  ! <what>` / `    Held: <reason>`. The reason is printed as given and does not go through `plain()`. `_ALSO["hold"] = ("held item", "held items")`. The "Your part" line for holds only is `Your part: clear the hold once its reason is settled, or put it off.` `nextquestions`: a `hold` question has header `Held`, the text `<what> is held: <reason>. Clear the hold?`, and the options `Clear the hold` (steps `[command]`, action `{"what": "hold cleared", "target": <item>, "undo": "cplat dispatch hold <key> --reason \"<reason>\""}`) and Later.

`cplat next --json`, an addition:

| Field | Type | Null | Meaning |
|---|---|---|---|
| `waiting.entries` | array | no | The items of the shown group, in the order of `waiting.items`. |
| `waiting.entries[].id` | string | no | The id of the item. |
| `waiting.entries[].kind` | string | no | The kind of the item, as in `cplat needs --json`. |
| `waiting.entries[].object` | object | no | What the item is about, as `items[].object` of `cplat needs --json`; not promised here. |
| `waiting.entries[].reason` | string | no | Why the item waits, in one line. |
| `waiting.entries[].command` | string | yes | The command that settles the item, null when there is none. |

The needs page row `items[].kind` adds `hold` to its list of kinds. `cplat needs --json` and `cplat next --json` stay `schema: 1`.
