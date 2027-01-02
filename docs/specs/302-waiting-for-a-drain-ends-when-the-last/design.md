# Design — 302 Waiting for a drain ends when the last unit has ended

## Decisions

- **One source for "over":** the wait, `dispatch wait`, the status line and the notice all read the drain record of spec 282 (`state.json` `drain = {"since", "written"}`): a drain is current while `steering.paused == "drain"` and the record is a dict; it is over when `written` is set. Nothing else decides it (non-goal "a second rule"). Each reader that has the repo calls `dispatch_drain.settle` first, as `status` and `plan` do, so no running loop is needed when nothing is open.
- **Ended units come from `state.history`:** every end of a local unit (`dispatch_units._end`) and of a remote one (`_end` through `report-claim`/`escalate`, `dispatch_remote._abandon`) appends a history entry with `ended_at`. The ended units of a drain are the entries whose `ended_at` (local, naive) is at or after `since` (UTC, converted to local), in history order. No new record is written.
- **`<how>` mapping:** outcome `done` → `shipped`; `escalated` and `stuck` → `escalated: <reason>` (a stuck unit is an escalated one that also needs a person, as `report_doc` and `WAIT_EVENTS` already count it); every other outcome (`failed`, `lost`, `abandoned`, ...) → `failed: <reason>`. The reason is one line (`dispatch_view._one_line`), and the outcome word stands in when the entry has no reason.
- **The notice is a needs-style item that `notify_pass` adds like the reminders**, not an entry of `needs.json`: it asks nothing of the person, so `cplat needs`, `next` and the stops screen stay as they are. Its id `drained:<owner/name>:<since>` makes one notice per drain; the notify state file (`notify/dispatch-<slug>.json`) keeps it sent across restarts. When the drain is lifted the item leaves the pass and `notify.process` resolves it; an item deferred by quiet hours was never sent, so it is dropped (AC-302.6).
- **`drained` is a `defer` kind** in `notify_pass` (delayed to the end of quiet hours, like `idle`, `slow`, `reminder`) and a `DESKTOP_INSTANT`, not a `GITHUB_INSTANT`, event (A8). Unlike `reminder`, no channel is forced off: `notify.yaml` may set every cell.
- **The cycle settles before it notifies:** `run_cycle` calls `dispatch_drain.settle` before `notify_pass` (today it is after), so the cycle that records the drain also sends its notice.
- **Wrong use exits 1, not 2:** `dispatch.main` maps `ItemRefused` to 2, which is the time limit here (A1). The checks of `pause` flags print `ERROR: ...` to stderr and return 1 themselves, before the policy is read and before `ds.pause`.
- **`pause --wait` is a wait only with `--wait`** (ADR-115, spec note): `waitdetach._matches` matches `("dispatch", "pause")` only when `--wait` is in argv, like `system ship next --wait` and `events --follow`. The run record name is `dispatch pause --wait`, so the scan of `test_wait_commands_listed.py` maps it to that rule.
- **"Dispatcher gone" is measured by the waiting process:** the wait starts a 60 s clock at the first look that finds no loop (`ds.loop_alive` false) and resets it when a loop holds the lock again, so a restart of the loop (exec in place or detached restart) does not end it (A6).
- No ADR: every choice here is local to these commands and follows ADR-115 and spec 282.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_drain.py` | the drain view (`current`), the ended units, their lines and counts, the time format, the notice item; `settle` as before | changed |
| `scripts/cplat/dispatch_view.py` | `status_doc` adds `drained_since`; `check`/`wait_result` take an optional `repo`, settle, end a drain wait (`IDLE: ... drained since`), exit 3 when the loop is gone during a drain; `open_lines` shared with the drain wait | changed |
| `scripts/cplat/dispatch_status_text.py` | the first line gains `  drained since <time>` | changed |
| `scripts/cplat/dispatch_drain_wait.py` | the loop of `pause --drain --wait` and its result lines | new |
| `scripts/cplat/dispatch.py` | `pause --wait [--timeout S]`: checks, the wait, the run record; `wait` passes the repo | changed |
| `scripts/cplat/waitdetach.py` | `dispatch pause ... --wait` is a detached wait under `cplat headless` | changed |
| `scripts/cplat/dispatch_notify.py`, `notify_config.py`, `notify.py`, `dispatch_cycle.py` | the `drained` event: kind, defaults, defer, the item in `notify_pass`, settle before notify | changed |

## Contract

### Time format (every line below)

`<time>` is a UTC stamp shown in local time: `HH:MM` when it is today, else `YYYY-MM-DD HH:MM` (`dispatch_drain.when(utc_iso, now=None) -> str`; `now` defaults to `ds.now()`, so tests fix it through `ds.now`).

### Ended unit line

`  <unit> <item> <how>` (two spaces in front), one per history entry ended at or after the drain's `since`, in history order; `<how>` per the mapping in Decisions. Example: `  issue-7.1 #7 shipped`, `  spec-012.1 spec-012 escalated: 3 CI fix rounds without progress`, `  issue-9.1 #9 failed: lost`.

### Open unit lines (TIMEOUT and GONE)

The lines `cplat dispatch wait` prints after its `TIMEOUT:` today, unchanged: `  <unit> <item> <phase> since HH:MM` per local unit not ended, then `  remote <claim_id> <item> lease until HH:MM` per building remote claim. `dispatch_view.open_lines(slug) -> tuple[int, list[str]]` returns (count, lines); `check` uses it too.

### `cplat dispatch pause --drain --wait [--timeout S]`

Checks first, nothing changed and the policy not read when one fails; stderr, exit 1:

| Use | Line |
|---|---|
| `--wait` without `--drain` | `ERROR: --wait needs --drain (cplat dispatch pause --drain --wait [--timeout S])` |
| `--timeout` without `--wait` | `ERROR: --timeout needs --wait (cplat dispatch pause --drain --wait [--timeout S])` |
| `S` not a whole number in 1..7200 | `ERROR: --timeout <S> is not allowed (allowed: 1..7200 seconds)` |

Then it drains exactly as `pause --drain` (same first line `draining: running units finish, nothing new starts`; a drain that runs keeps its `since`) and waits. Every look (at most every 2 s) settles the drain, then decides in this order:

| Exit | When | Lines after the `draining:` line |
|---|---|---|
| 1 | no drain is current, or its `since` differs from the one the wait began with | `LIFTED: the drain was lifted before it was over`, ended units of the drain the wait began with |
| 0 | the drain is over (`written` set) | `DRAINED: since <time of written>`, ended units |
| 3 | no loop for 60 s in a row and the drain not over | `GONE: no dispatcher process runs (cplat dispatch start)`, open unit lines, ended units |
| 2 | `S` seconds passed (default 540) | `TIMEOUT: <n> unit(s) running after <S>s`, open unit lines, ended units |

The wait never reads or marks dispatcher events (`ds.events_unseen`/`mark_seen`), so an escalation or red check stays unseen for `cplat dispatch wait`. Run record: `waits.record(repo, "dispatch pause --wait", body)`, result words `reached`, `lifted`, `timeout`, `gone`. Under `cplat headless` the command runs detached (`waitdetach`); without `--wait`, `pause` is not a wait.

### `cplat dispatch wait [--timeout S]`

`dispatch_view.wait_result(slug, timeout, *, repo=None, sleep, clock)`; `_wait` passes `repo`. With a repo each look settles the drain first. Order of one look:

1. unseen `escalated`/`red`/`stuck` events → exit 1 as today (they win over a drain that is over);
2. a current drain that is over → exit 0: `IDLE: no unit runs, drained since <time of written>`, the ended units, then `no dispatcher loop runs for this repo (cplat dispatch start)` when no loop runs;
3. nothing runs and nothing queued → exit 0, today's `IDLE: no unit runs and nothing ready is queued` (no drain, or a drain not yet settled because no repo was given);
4. a current drain not over and no loop for 60 s in a row → exit 3: `GONE: no dispatcher process runs (cplat dispatch start)`, open unit lines, ended units;
5. time up → exit 2 as today.

A lifted drain simply stops matching 2 and 4. Run record result word for exit 3: `gone`. Without a drain nothing changes.

### `cplat dispatch status`

- Text: when a drain is over, the first line is `dispatcher: <running (pid N) | not running>  [drain]  drained since <time>`; otherwise unchanged.
- `--json`: new top-level field `drained_since`: string, nullable — the drain record's `written` (`YYYY-MM-DDTHH:MM:SSZ`) while a drain is current and over, else null. `docs/JSON-OUTPUTS.md` gets the row ``| `drained_since` | string | yes | When the current drain was over (UTC), null when no drain is over. |``.

### Notice `drained`

- Item added by `dispatch_notify.notify_pass` (from `dispatch_drain.notice_item(slug)`, None unless a drain is current and over):
  `{"id": "drained:<owner/name>:<since>", "kind": "drained", "reason": "drained: <owner/name>: no unit runs since <time> (<a> shipped, <b> escalated, <c> failed)", "detail": "<the ended unit lines joined by newlines, or 'no unit ended during the drain'>", "since": "<written>", "stage": "Build", "cwd_repo": "<owner/name>", "object": {"type": "repo", "repo": "<owner/name>", "spec": null, "run_id": null}}`.
  The counts are the ended units by `<how>`; an empty drain still sends `(0 shipped, 0 escalated, 0 failed)`.
- `notify.events_of` treats `drained` like `idle`/`slow`/`reminder`: title = `reason` (the notice line), text = `detail`.
- `notify_config.EVENTS` and `DESKTOP_INSTANT` add `drained`; `GITHUB_INSTANT` does not. `dispatch_notify.KINDS` and `SYSTEM_KINDS` add it (a system's notifier never sends it); `notify_pass` passes `defer=("idle", "slow", "reminder", "drained")`.
- `docs/notifications.md` lists `drained` in the events table and in the sentences on what the dispatcher sends and what quiet hours delay.

## Data

No new state. Read: `state.json` `drain` and `history`; written only through the existing `settle`. Notify state: one record per drain id in the dispatcher's notify state file.
