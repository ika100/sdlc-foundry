# Design — 271 The dispatcher raises idle, slow and unanswered needs

## Decisions

### Amendment 2027-01-02 (reminders off GitHub; the delta over main)

The first build shipped in #1850 and is described below; this amendment changes only the channels of reminders and closes two gaps the verification named. Everything else in this file stands.

- **A reminder never has a GitHub cell (AC-271.11, AC-271.13).** `notify_config.cells_for` sets `github` to `off` for event `reminder`, whatever the preset or `notify.yaml` says, and `reminder` leaves `GITHUB_INSTANT`. One rule in one function covers both the default and an explicit file; the system notifier never sends `reminder`, so nothing else routes it. ADR: [docs/adr/192-reminders-never-go-to-github.md](../../adr/192-reminders-never-go-to-github.md).
- **`events.reminder.github: instant` stays valid (AC-271.12, A7).** `load` accepts it as today; `doctor_checks` adds one warn row. Refusing the file would stop every other notification.
- **Old reminder issues are closed from the notify state, not from a GitHub search (AC-271.11, A6).** The dispatcher's notify state (`notify/dispatch-<owner>__<name>.json`) holds every reminder record with its issue URL in `sent.github.ref`. Each pass, before sending, `notify._process` closes the issue of every `reminder` record whose `sent.github.ref` is a URL, resolved or not, then removes `sent.github` and sets `github_closed`. Only URLs the dispatcher itself stored are touched ("touches no other issue"), and records resolved earlier whose close failed are caught too. A failed close leaves the record as it is, so the next pass tries again. It runs in quiet hours too, because closing notifies nobody. The dispatcher state's reminder counts are not touched (the counts carry on), and an open reminder event keeps its other channels as `already`, so the desktop does not repeat it.
- Follows note "the last reminder issue of a need that is still open needs its own closing step": the step above is that closing step.
- **Idle reasons read spec 272's `waits_for.text` (AC-271.2, follow-up of verification.md).** `_waiting` takes `waits_for` from `last_cycle.waiting` by `item` into the queue rows, so the reason matches `dispatch status`, as this design promised once the field exists.
- **The status rows have one source (AC-271.8, follow-up of verification.md).** `dispatch_view._watchdog_rows` returns `dispatch_watchdog.open_rows(state)`, so `status` and `open_rows` agree on a reminder's `since` (the need's `since`, else `first`).
- Texts of reminders, the 3-reminder cap, `remind_after`, the quiet-hour delay and the state stay as shipped (AC-271.10). AC-271.1 and AC-271.6 are withdrawn: the tests citing them move to AC-271.10 and AC-271.13, and the ones that expect a reminder issue change to expect none.

### First build (#1850)

- **One new module, `dispatch_watchdog.py`, called from each cycle (A5).** `run_cycle` calls `dispatch_watchdog.check` after `_record`, so the idle check reads the same `last_cycle` record (queue, held, slots) that `cplat dispatch status` prints (note "the idle check reads the same schedule snapshot"). The watchdog only reads units and writes its own state section and need items; it never stops, restarts or kills a unit (AC-271.5, non-goal).
- **`idle` and `slow` are need items in `needs.json`; reminders are not.** `idle`/`slow` re-appear in `write_needs` each cycle while open and drop out when closed, so `notify.process` sends them once and resolves them on close. A reminder is a separate notification event `reminder:<need id>:<k>`, added to the notify pass only (not to `needs.json`, so `cplat needs` does not list the same stop twice). Reminder k stays in the pass until k+1 replaces it or the need closes. This keeps the existing rule "No event is notified twice" and needs no change to the notify state.
- **The reminder clock lives in the dispatcher state** (`state.watchdog.reminders`, note "per-need count and last-notified time"): `first` is the cycle that first saw the need open, which is the cycle whose notify pass first notified it. A need whose notify record was `dropped` (#355: stale, finished, duplicate) was never notified and gets no reminder.
- **Quiet hours delay, never drop (A4).** Reminders only advance outside quiet hours. `notify.process` gains `defer: tuple[str, ...]`: an event of a deferred kind in quiet hours records nothing, so the first pass after the window sends it. The dispatcher passes `defer=("idle", "slow", "reminder")`. Every other event keeps the existing quiet behaviour (held for the digest).
- **Policy keys sit in one `watchdog:` mapping** (`watchdog.remind_after`, `watchdog.idle_after`, `watchdog.slow_factor`), like `guard:`. The error names the dotted key. Durations are strings `<n>m|<n>h|<n>d`, read by the existing `autonomy.parse_duration`, as `undoWindow` is.
- **Idle compares against the effective `slots`, not the pace band.** The spec says "`slots`, or `ship_slots`". A pace band that caps the running units is therefore idle, and its reason names it. This is the case of 2026-12-22 (1 of 4 slots used all day). Every start hold of the gate is not idle: paused, drain, budget caps, the plan stop level, usage unknown, first reading (`why_not is not None`). This covers AC-271.3's "paused by the person" and "budget stop".
- **`ship_slots` is read as `policy.values.get("ship_slots", 1)`**, so the watchdog works before and after spec 270. The reason of a queued item takes 272's `waits_for.text` once that field exists in the cycle record.
- **The slow baseline counts units with outcome `done` only** (A2). Clean runs give the "usual" time, and escalations stop at random points. The history entry gains `mode`. An older entry without `mode` counts as `single` for kind `fix` (a fix always runs single) and is skipped for other kinds. Remote claims are not checked for slowness: the dispatcher has no phase or log of them.
- **Reminders are notified by the dispatcher in a system-linked repo only for the kinds that the dispatcher itself notifies there.** `SYSTEM_KINDS` gets `idle`, `slow` and `reminder`, and the watchdog reminds only needs of a kind in `notify_kinds(repo)`. In a system repo that is only `stuck`, because escalations are the system notifier's.
- Departs from note "`SYSTEM_KINDS` gets `idle` and `slow`": it gets `reminder` too, because a `stuck` reminder in a system repo otherwise has no sender.
- The pattern outlives this feature: the dispatcher watches its own delivery and only reports. Future watchdog kinds follow it. ADR: [docs/adr/173-dispatcher-watchdog.md](../../adr/173-dispatcher-watchdog.md).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_watchdog.py` | `settings`, `check` (idle, slow), `reminders`, `open_rows`, `digest_lines`; state section `watchdog`. Amended: `_waiting` joins `waits_for` | shipped; changed |
| `scripts/cplat/dispatch_units.py` | history entry gains `mode` | shipped |
| `scripts/cplat/dispatch_notify.py` | kinds; `write_needs(..., watchdog=)`; `notify_pass` adds reminders and defers; digest section Watchdog | shipped |
| `scripts/cplat/dispatch_cycle.py` | calls `check`, passes its items to `write_needs`, the policy to `notify_pass` | shipped |
| `scripts/cplat/notify_config.py` | events `idle`, `slow`, `reminder` in the preset. Amended: no GitHub cell for `reminder`, doctor warning | shipped; changed |
| `scripts/cplat/notify.py` | `events_of` for the three kinds; `process(defer=)`. Amended: closes old reminder issues | shipped; changed |
| `scripts/cplat/dispatch_policy.py` | `watchdog` mapping, defaults, range checks | shipped |
| `scripts/cplat/dispatch_view.py` | `watchdog:` status line, `watchdog` JSON field, plan flattening. Amended: rows from `open_rows` | shipped; changed |
| `docs/dispatch.md`, `docs/notifications.md` | amended: reminders desktop only, old issues closed, doctor warning | changed |

## Contract

### Policy (`.platform/dispatch.yml`)

```yaml
watchdog:
  remind_after: 2h      # duration, >= 30m
  idle_after: 30m       # duration, >= 10m
  slow_factor: 2        # number, >= 1.5
```

- `DEFAULTS["watchdog"] = {"remind_after": "2h", "idle_after": "30m", "slow_factor": 2}`. `DEFAULTED_KEYS` adds `watchdog.remind_after`, `watchdog.idle_after` and `watchdog.slow_factor`.
- Errors, through the existing `_bad`/`_unknown`, are exact (`<v>` is the value as written):
  - `.platform/dispatch.yml: watchdog.remind_after: <v> is not allowed (allowed: a duration of at least 30m, like 2h or 90m)`
  - `.platform/dispatch.yml: watchdog.idle_after: <v> is not allowed (allowed: a duration of at least 10m, like 30m or 1h)`
  - `.platform/dispatch.yml: watchdog.slow_factor: <v> is not allowed (allowed: a number >= 1.5)` (a bool is refused)
  - `.platform/dispatch.yml: watchdog.<k>: unknown key (allowed: remind_after, idle_after, slow_factor)`
- A non-string duration (`remind_after: 120`) gets the same "not allowed" line.
- `cplat dispatch plan` text shows `  watchdog.remind_after: 2h (default)` and the same for the other two keys.

`dispatch_watchdog.settings(policy) -> Settings(remind_after: timedelta, idle_after: timedelta, slow_factor: float)` reads `policy.values.get("watchdog")` and falls back to the defaults. Constants: `MAX_REMINDERS = 3`, `FALLBACK = 5 h`, `BASELINE_UNITS = 10`, `MIN_BASELINE = 3`.

### State (`state.json`, key `watchdog`, created on first use)

```python
{"idle": {"since": iso | None, "need": dict | None},     # since: local stamp of the first cycle of the current idle span
 "slow": {"<unit>": need},                              # open slow needs by unit id
 "reminders": {"<need id>": {"first": iso, "count": int, "last": iso | None, "item": str, "kind": str, "since": iso}},
 "log": [{"kind": "idle" | "slow", "item": str, "start": iso, "end": iso}],   # closed needs, newest last, at most 200
 "spans": [{"start": iso, "end": iso}]}                 # closed idle spans (any length), at most 500
```

Times are local `ds.stamp()`. Entries older than 90 days are pruned by `check`. The amendment does not change this section.

### `check(repo, slug, policy, out: CycleResult, gate, units) -> list[dict]`

It returns the open `idle`/`slow` need items, which the cycle passes as `write_needs(..., watchdog=items)`.

**Idle** (AC-271.2, AC-271.3). It reads `last_cycle` after `_record`.
- `waiting` = the `queue` rows in order, then the `held` rows with reason `ship-busy` in order. Amended: a row without `waits_for` takes the `waits_for` of the `last_cycle.waiting` row with the same `item`, when there is one.
- Room for a row: `slots.free > 0`. A `ship` row also needs fewer than `ship_slots` running ship units (local units not ended plus `dispatch_claims.slot_rows` of kind ship).
- The span holds when `out.why_not is None`, `out.started` is empty, and some waiting row has room. Otherwise the span ends: its `{start, end}` goes into `spans`, an open need goes into `log`, and `idle` is reset.
- While the span holds: `since` is set at its first cycle. Once `now - since >= idle_after`, the need is raised once and then kept unchanged until the span ends.

```json
{"id": "idle:<owner/name>:<since as UTC YYYY-MM-DDTHH:MM:SSZ>", "kind": "idle", "stage": "Build",
 "object": {"type": "dispatch", "repo": "<owner/name>", "spec": null, "run_id": null, "issue": null,
            "component": null, "version": null, "pr": null, "url": null},
 "since": "<since, UTC>", "reason": "idle: <k> of <n> slots used for <minutes> min while <m> items wait (<reasons>)",
 "command": "cplat dispatch status", "cwd_repo": "<owner/name>",
 "consequence": {"used": k, "slots": n, "waiting": ["<item>", "..."]}, "way_back": null}
```

- `k = slots.total - slots.free` and `n = slots.total`. `minutes` is the whole minutes since `since` at raise time. `m = len(waiting)`.
- `<reasons>` covers up to the first 3 waiting rows, as `<item>: <reason>` joined by `; `. The reason is the first of these that applies:
  1. the row's `waits_for.text` (spec 272; amended: joined from `last_cycle.waiting`);
  2. `ship-busy (<detail>)`, or `ship-busy` without a detail;
  3. `pace band (at most <m> running)` when `gate.max_running` is not None and the running units are `>= gate.max_running`;
  4. `not started`.
- The status and digest item of an idle need is `consequence.waiting[0]`.

**Slow** (AC-271.4, AC-271.5).
- For each local unit whose status is not in `ENDED` and is not `paused`, with no open slow need: `elapsed = now - started_at`.
- Baseline: the history entries with the same `kind` and `mode` and `outcome == "done"`, the last 10 by `ended_at`, `median(ended_at - started_at)`.
- Threshold: `slow_factor × median` with at least 3 entries, else 5 h. When `elapsed > threshold`, the need is raised once per unit id (one unit id = one unit run).
- When the unit's status is in `ENDED`, or its unit file is gone, the need moves to `log` with `end = now`.
- A paused unit keeps an open need but never raises one.

```json
{"id": "slow:<owner/name>:<unit>", "kind": "slow", "stage": "Build",
 "object": {"type": "run", "repo": "<owner/name>", "spec": "<unit.spec or null>", "run_id": "<unit.run_id>",
            "issue": <N or null>, "component": null, "version": null, "pr": null, "url": null, "log": "<unit.log>"},
 "since": "<raise time, UTC>",
 "reason": "slow: <unit> running <h> h in phase <phase> (usual <median> h); log: <unit.log>",
 "command": "cplat dispatch status", "cwd_repo": "<owner/name>", "consequence": {"threshold_h": float}, "way_back": null}
```

- `<h>` and `<median>` have one decimal (`f"{x:.1f}"`). Below 3 baseline units the part reads `(usual unknown)`.
- `<phase>` is `dispatch_view._phase(unit)`, the phase status shows.

### `reminders(slug, doc, kinds, settings, cfg, notify_state, now) -> list[dict]` (AC-271.10)

Unchanged by the amendment; only the channels that send its items change (Notifications below).

- The open needs are the `doc["items"]` of kind `escalation` or `stuck` whose kind is also in `kinds` (`notify_kinds(repo)`). A need whose notify record (`notify_state["events"][id]`) has `dropped` is skipped.
- A new open need gets `{first: now, count: 0, last: None}`.
- A record whose need is gone is deleted: answered, resumed or skipped, so it is never reminded. A record whose kind is listed in `doc["unavailable"][].kinds` is kept, because the need may only be hidden.
- Outside quiet hours (`notify.in_quiet_hours(cfg, now)` false): when `count < 3` and `now - (last or first) >= remind_after`, then `count += 1` and `last = now`.
- For each record with `count >= 1`, one item:

```json
{"id": "reminder:<need id>:<k>", "kind": "reminder", "stage": "<need stage>", "object": <need object>,
 "since": "<need since>", "reason": "reminder <k>: <item> waits for you since <time> (<hours> h)",
 "detail": "<need reason>", "command": "<need command>", "cwd_repo": "<need cwd_repo>",
 "consequence": null, "way_back": null}
```

- `<item>` is `#<N>` for an issue, else `object.spec`, else `object.run_id`.
- `<time>` is the need's `since` in local time as `YYYY-MM-DD HH:MM`.
- `<hours>` is `now - since` in hours with one decimal.

### `open_rows(state) -> list[dict]` (AC-271.8)

The rows are `[{"kind", "item", "since", "text"}]`:
- the open idle need (item `consequence.waiting[0]`);
- each open slow need (item = unit id);
- each reminder with `count >= 1` (item as above, `since` = the need's `since`, else `first`; text `reminder <k> of 3`).

Amended: `dispatch_view._watchdog_rows(state)` returns these rows (`item` and `text` as strings), so `status` text and `status --json` use the one source.

Status text, one line after `escalated today` and only when rows exist: `watchdog: <kind> <item>, <kind> <item>, ...`. Example: `watchdog: idle spec-266, slow spec-265.1, reminder #42`. `status --json` adds `"watchdog": [...]` (always present, `[]` when none).

### `digest_lines(state, last, now) -> list[str]` (AC-271.7)

The section is empty when it has no line. Otherwise:

```
Watchdog:
- <kind> <item>: <YYYY-MM-DD HH:MM> to <YYYY-MM-DD HH:MM | open> (<h> h)
- slots idle while work waited: <h> h
```

- It has one line per `log` entry whose `end > last`, plus each open idle or slow need (end `open`, duration up to `now`), ordered by start.
- The idle hours are the overlap of `spans` plus the current open span with `(last, now]`. The idle line appears when they are > 0.
- `dispatch_notify._sections` adds `"Watchdog"` after `Queue`, and `digest_text` counts it as a section.

### Notifications

```python
notify_config.EVENTS += ("idle", "slow", "reminder"); DESKTOP_INSTANT += same
notify_config.GITHUB_INSTANT += ("idle", "slow")          # amended: "reminder" is not in it (AC-271.13)

notify_config.cells_for(cfg, event, shape) -> dict[str, str]
    # PLATFORM_ESCALATION applies to "escalation" only (unchanged).
    # Amended: for event "reminder", cells["github"] = "off" always, also when cfg.explicit has "reminder.github"
    # (AC-271.11, AC-271.13). Slack, e-mail and desktop follow the file as for every other event (AC-271.10).

notify_config.doctor_checks()
    # Amended (AC-271.12): when cfg.events["reminder"]["github"] == "instant" and "reminder.github" in cfg.explicit,
    # one row check(WARN, "notify.yaml", "events.reminder.github has no effect: reminders no longer go to GitHub",
    #              f"remove events.reminder.github from {default_path()}"), before the channel rows.
    # load() keeps accepting the cell; every other setting of the file applies.

notify._process: amended (AC-271.11), right after the state is loaded, before the events are handled, inside the lock:
    for rec in state["events"].values():                       # every record, resolved or not; also under scope, also in quiet hours
        ref = ((rec.get("sent") or {}).get("github") or {}).get("ref") or ""
        if rec.get("event") != "reminder" or not str(ref).startswith("http"):
            continue                                           # records of other events are never touched
        try: gh(["issue", "close", ref])                       # an issue closed already is fine
        except Exception as e: _log(f"could not close reminder issue {ref}: {e}"); continue   # the next pass tries again
        del rec["sent"]["github"]; rec["github_closed"] = _iso(when)

notify.events_of: kinds "idle", "slow", "reminder" ->
    {"event": kind, "title": item["reason"], "text": item.get("detail") or item["reason"]  (reminder: detail + "\n" + command),
     "repo": object.repo or cwd_repo, "number": None, "prod": False, "spec": <item as above>, "stage": ..., "since": ...}
notify.process(..., defer: tuple[str, ...] = ())   # in quiet hours an instant cell of a deferred event records nothing
                                                   # and reports the channel under "quiet"; a later pass sends it

dispatch_notify.KINDS = (... existing ..., "idle", "slow", "reminder")
dispatch_notify.SYSTEM_KINDS = ("budget", "stuck", "hold", "idle", "slow", "reminder")
dispatch_notify.write_needs(slug, items, issues=None, *, watchdog: list[dict] | None = None)
    # watchdog None keeps the idle/slow items already in the file (calls from dispatch_units); a list replaces them
dispatch_notify.notify_pass(repo, slug, doc=None, *, policy=None)
    # doc = inbox(repo); policy None -> dispatch_policy.load(repo), defaults on PlatformError
    # items += dispatch_watchdog.reminders(...); process(..., defer=("idle", "slow", "reminder")); the reminder state is saved
```

With no `notify.yaml`: `idle` and `slow` go to the desktop and GitHub, `reminder` to the desktop only, in a `platform` repo too (AC-271.13). A reminder is never a GitHub issue, comment or assignment (AC-271.11). `cplat dispatch inbox` (`INBOX_KINDS`) does not change. The spec 167 notices keep their text and channels, and a unit that starts, lands or ends well still sends nothing (AC-271.9).

### Public JSON (`docs/JSON-OUTPUTS.md`, shipped, schema stays 1)

| Field | Type | Null | Meaning |
|---|---|---|---|
| `watchdog` | array | no | The open watchdog notices of the dispatcher: idle slots, slow units, reminders. |
| `watchdog[].kind` | string | no | idle, slow or reminder. |
| `watchdog[].item` | string | no | The first waiting item, the unit, or the item reminded of. |
| `watchdog[].since` | string | no | Since when the notice is open. |
| `watchdog[].text` | string | no | The notice in one line. |

In `cplat needs --json`, the meaning of `items[].kind` adds `idle` and `slow`.
