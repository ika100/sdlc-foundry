# Design — 282 Local events tell a waiting session when something finishes

## Decisions

- **One append-only file per machine.** The event list is `<state root>/events/events.jsonl` (`<state root>` = `dispatch_state.state_root()`, i.e. `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry`). Line 1 is a header with the list id; every further line is one event. A lost file is a new file with a new header, so "lost and recreated gets a new id" (AC-282.4) needs no second file that could get out of step. ADR: to be created with `cplat adr add local-event-list --decision "Each machine keeps one append-only event list under its state directory; readers keep their own position and writers never fail the work they describe"` (the architect session had no shell; the orchestrator runs it).
- **Departs from note "Build on the dispatcher's numbered events":** the dispatcher's events stay as they are (per repo, `seen` flag, read by `cplat dispatch wait`, AC-282.11) and the new list sits beside them, reusing their pattern (flock, number under the lock, atomic rewrite). Extending `state.json` would put every repo's and every run's events into one repo's state document and the shared `seen` flag is exactly what AC-282.3 forbids.
- **Writers serialise on `events/events.lock`** (`fcntl.flock`) and append one complete line with one `os.write` on an `O_APPEND` descriptor. The number is the last line's `seq` + 1 (or the header's `pruned_through` + 1 when no event is retained). That gives AC-282.10's 1000 consecutive numbers without a counter file.
- **Readers take no lock.** They read whole lines only (a line without its `\n` is not there yet), poll once a second (`POLL = 1.0`, within AC-282.1's 5 s) by `os.stat` (inode, size) and re-open when the inode changed (a prune or a replaced list).
- **Pruning** happens in a writer, under the lock, at most once an hour (`header.pruned_at`): events whose `at` is older than 30 days are dropped by rewriting the file through a temp file and `os.replace`; `pruned_through` becomes the highest dropped `seq`. The list id stays.
- **Positions are `<list>:<seq>`.** Consumers treat them as opaque (the page says so); the format is written here so the tests can build a position of another list or above the newest number.
- **Writing never fails the caller** (AC-282.10). `events.emit` catches every exception, prints `note: event not written: <cause>` on stderr and returns None. It never prints on stdout.
- **Every run that ends writes its own `run-ended`** (A11), the dispatcher's run record of a remote claim too: when a claim ends, its local run record's `runs.finish` writes `run-ended` with the run id as `ref`, and the claim event of AC-282.7 is a second event with the claim id as `ref`. Kinds `wait`, `pr-wait` and `benchmark`, and every run with `benchmark_of` (a run inside a benchmark), write no `run-ended`; a `benchmark` run writes `benchmark-finished` instead.
- **Releases name the tag.** `release-finished` has `ref` = the tag (`v<version>`) and `repo` = the released repo. `cplat system release wait` writes one per component of the release (repo = the component's repo, tag = `v<planned version>`), once per release: the state file records `events_written`.
- **The follow is a wait** (ADR-115, AC-282.5): `waitdetach` matches `events` only with `--follow` (like `system ship next --wait`), and the follow runs inside `waits.running("cplat events --follow")`. `cplat events` without `--follow` is not a wait.
- **Public page:** two sections, `cplat events` (an event line) and `cplat events (control line)`, because the page format cannot say "null in one kind of line, missing in the other". `json_outputs.STREAMS` names them; `PUBLIC = OUTPUTS + DOCUMENTS + STREAMS`.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/events.py` | the list: header, `emit`, `read`, prune, positions, gap detection, merged helper | new |
| `scripts/cplat/eventscmd.py` | `cplat events [--after P] [--follow] [--kind K]… [--repo R] [--once] [--timeout S] [--json]` | new |
| `scripts/cplat/cplat.py` | `"events": "eventscmd"` in PLUMBING, a usage line | changed |
| `scripts/cplat/waitdetach.py` | `events --follow` is a wait command | changed |
| `scripts/cplat/runs.py` | `finish` writes `run-ended` / `benchmark-finished` | changed |
| `scripts/cplat/dispatch_report_claim.py`, `dispatch_remote.py` | claim events (accepted outcome, landing end, lease lost) | changed |
| `scripts/cplat/dispatch_drain.py` | `settle(repo, slug)`: the one `drained` event of a drain | new |
| `scripts/cplat/dispatch_state.py`, `dispatch.py`, `dispatch_cycle.py` | the drain record; `settle` called by pause, plan, status and every cycle | changed |
| `scripts/cplat/land_merge.py`, `appship_merge.py`, `ship.py` | `pr-merged` after each merge `cplat` made | changed |
| `scripts/cplat/platrelease_publish.py`, `comprelease.py`, `sysrelease_wait.py` | `release-finished` | changed |
| `scripts/cplat/json_outputs.py`, `docs/JSON-OUTPUTS.md` | the two public sections | changed |

## Contract

### Storage (internal, for the tests)

`<state root>/events/events.jsonl`:

```
{"schema": 1, "list": "<32 lowercase hex>", "created": "<UTC>", "pruned_through": 0, "pruned_at": null}
{"schema": 1, "kind": "run-ended", "list": "...", "seq": 1, "at": "2026-12-29T10:00:00Z", "repo": "o/r", "ref": "run-…", "run_kind": "ship", "outcome": "done"}
```

Stored events carry every printed key except `position` (the reader adds it). A header that does not parse makes the next writer move the file to `events.jsonl.broken-<UTC stamp>` and start a new list (new id); a reader then sees `replaced`. Lock: `<state root>/events/events.lock`.

### Python API (`events.py`)

```python
SCHEMA = 1
KEEP_DAYS = 30
POLL = 1.0                                   # seconds; seam
KINDS = ("run-ended", "drained", "pr-merged", "release-finished", "benchmark-finished")
OUTCOMES = {
    "run-ended": ("done", "escalated", "failed", "abandoned",                       # local runs (AC-282.6)
                  "ready-to-land", "unfinished", "usage-limit", "lost"),            # remote claims (AC-282.7, A12)
    "drained": ("done",),
    "pr-merged": ("merged",),
    "release-finished": ("done", "failed"),
    "benchmark-finished": ("done", "failed"),
}
def utcnow() -> datetime                     # seam
def path() -> Path                           # <state root>/events/events.jsonl
def emit(kind: str, *, repo: str | None, ref: str | None, outcome: str, run_kind: str | None = None) -> int | None
    # seq written, or None after printing `note: event not written: <cause>` on stderr. Never raises.
    # An unknown kind/outcome is not written (note line, cause "unknown kind <k>" / "unknown outcome <o> for <k>").
def merged(repo_dir: Path, pr: str) -> None  # emit("pr-merged", repo=<owner/name of the PR>, ref=<PR number>, outcome="merged")
def parse_position(text: str) -> tuple[str, int]   # ValueError unless ^[0-9a-f]{32}:\d+$
def position(list_id: str, seq: int) -> str
```

`<cause>` is one line: `<ExceptionName>: <message>` (for example `PermissionError: [Errno 13] Permission denied: '/…/events'`).

### `cplat events`

```
cplat events [--after POSITION] [--follow] [--kind KIND]... [--repo OWNER/NAME] [--once] [--timeout SECONDS] [--json]
```

- `--json` is accepted and changes nothing (A8). `--timeout` default 540, allowed 1..7200; it only limits `--follow`.
- `--once`: exit 0 right after the first event printed (in either mode).
- Filters apply to events only; control lines always print. `--kind` repeats (any of them matches); `--repo` matches `repo` exactly.

Usage errors (exit 1, nothing on stdout, one `ERROR:` line on stderr that names the allowed values):
- unknown kind: `ERROR: unknown kind <k> (allowed: run-ended, drained, pr-merged, release-finished, benchmark-finished)`
- malformed position: `ERROR: malformed position <p> (allowed: a position printed by cplat events)`
- timeout: `ERROR: timeout <t> is not allowed (allowed: 1..7200 seconds)`
- the list cannot be opened or created: `ERROR: cannot open the event list: <cause>`.

Flow:

1. Open the list (create it when missing). Let `L` = list id, `N` = newest seq (0 when none), `P` = `pruned_through`.
2. Decide the start:
   - no `--after`, `--follow`: from = `N` (AC-282.1: no older event).
   - no `--after`, no `--follow`: from = `P` (all retained events, AC-282.3).
   - `--after <l>:<s>`: `l != L` or `s > N` → gap `replaced`; `s < P` → gap `expired`; else from = `s`.
3. Print the first line: `start` with position `L:from`, or `gap` with position `L:P` and `reason`, in which case from = `P`.
4. Print every retained event with `seq > from` that matches the filters, in number order.
5. After a gap: exit 3 at once (with or without `--follow`). Without `--follow`: exit 0. With `--once` and an event printed: exit 0.
6. `--follow`: poll every `POLL` s; print new matching events as they appear (exit 0 after the first with `--once`). When the file's list id changes (lost and recreated, or broken header): print a `gap` line `reason` `replaced`, position `<new>:<new P>`, the new list's retained matching events, exit 3. When `--timeout` s have passed since the start: print `TIMEOUT: no matching event within <t>s` on stderr, exit 2.

Exit codes: 0 done, 1 usage or unreadable list, 2 timeout, 3 gap. Every stdout line is flushed when printed.

### Lines on stdout

Event line (`cplat events`, schema 1):

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | 1 |
| `kind` | string | no | one of `KINDS`; readers ignore kinds they do not know |
| `position` | string | no | the position of this event; pass it to `--after` |
| `list` | string | no | the id of the event list |
| `seq` | integer | no | the event's number in the list, from 1, consecutive |
| `at` | string | no | when it was written, UTC `YYYY-MM-DDTHH:MM:SSZ` |
| `repo` | string | yes | `owner/name`, null when the event has none |
| `ref` | string | yes | run id, claim id, pull request number or release tag, as a string; null for `drained` |
| `run_kind` | string | yes | the run's kind for `run-ended` (`dispatch` for a remote claim), else null |
| `outcome` | string | no | one of `OUTCOMES[kind]` |

Control line (`cplat events (control line)`, schema 1):

| Field | Type | Null | Meaning |
|---|---|---|---|
| `schema` | integer | no | 1 |
| `kind` | string | no | `start` or `gap` |
| `position` | string | no | where the reading starts: events after it follow |
| `reason` | string | absent | `expired` or `replaced`; only on `gap` |

No line carries any other text (no reason of a run, title, log line or command).

### Writers

| Kind | Where | repo | ref | run_kind | outcome |
|---|---|---|---|---|---|
| `run-ended` | `runs.finish`, after the record left the active file, unless kind is `wait`, `pr-wait`, `benchmark` or the record has `benchmark_of` | `rec["repo"]` | `rec["run_id"]` | `rec["kind"]` | `rec["outcome"]` |
| `benchmark-finished` | `runs.finish` for kind `benchmark` | `rec["repo"]` | run id | null | `done` when the outcome is `done`, else `failed` |
| `run-ended` (claim) | `dispatch_report_claim.report` after `reported <cid>` (not for refused, already-reported or stale reports) | dispatcher slug | claim id | `dispatch` | the document's `outcome` |
| `run-ended` (claim) | `dispatch_remote._landed` (merged → `done`, else `escalated`) and the stuck branch of `advance_landings` (`escalated`) | slug | claim id | `dispatch` | as said |
| `run-ended` (claim) | `dispatch_remote._lost` (both branches) | slug | claim id | `dispatch` | `lost` |
| `drained` | `dispatch_drain.settle` | slug | null | null | `done` |
| `pr-merged` | `land_merge.merge` before each `("merged", …)` return; `appship_merge.merge` after its `gh pr merge` succeeded (not when the PR was merged already); `ship.py` gitops merge when `gh pr merge` exit 0 | PR's `owner/name` | PR number | null | `merged` |
| `release-finished` | `platrelease_publish.continue_from`: `done` before `RELEASED:`; `failed` when it raises `PlatformError` other than `StillRunning` (upgrade e2e red/absent/cancelled, gate failed, guard red/cancelled/absent, phase GUARD_RED). Not at the tag stop | `ship.service_slug(repo)` | `v<version>` | null | |
| `release-finished` | `comprelease.wait` with `--tag`: kind `green` → `done`; `red` or `no_run` → `failed`; UNKNOWN and `--commit` → none | `ship.service_slug(repo)` | the tag | null | |
| `release-finished` | `sysrelease_wait.main_wait` at `DONE`/`STOPPED`, once per release (`st["events_written"]`); per component: released → `done`, stopped → `failed`; `TIMEOUT`/`WAIT` → none | component repo | `v<version>` | null | |

`platrelease_publish.StillRunning(core.PlatformError)` is raised instead of `PlatformError` at the two timeout sites (upgrade e2e `timeout`, guard `timeout`); its text is unchanged.

### The drain record (`state.json`)

`st["drain"]`: `{"since": <stamp>, "written": <stamp> | null}` or null.

- `ds.pause(slug, drain=True)`: when `steering.paused` was not `drain`, set `drain = {"since": now, "written": null}`; a second `pause --drain` keeps the record (one drain, one event).
- `ds.pause(slug, drain=False)` and `ds.resume(slug)`: `drain = null` (a drain ended before it drained writes nothing).
- `dispatch_drain.settle(repo, slug) -> bool`: when `paused == "drain"`, the record exists with `written` null, no local unit is open (`status not in dispatch_units.ENDED`, minus `dispatch_units.dead_escalating`) and `dispatch_claims.live(slug)` is empty: set `written` under `ds.update` (only the call that flips it goes on) and `events.emit("drained", repo=slug, ref=None, outcome="done")`. Called by `dispatch._pause` (after the line), `_plan`, `_status` and at the end of `dispatch_cycle.run_cycle`.

### Docs

`docs/JSON-OUTPUTS.md`: the intro says "six outputs, two documents and the lines of `cplat events`"; the two sections above, each with `Schema: 1`, a paragraph on positions (opaque, pass back with `--after`), the kinds with their outcomes, and the rule "a release may add event kinds without a new `schema` number; readers ignore kinds they do not know". `docs/dispatch.md`: one paragraph on the `drained` event and `cplat events --follow --kind drained --once`.
