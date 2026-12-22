# Design — 270 Ship units run in parallel slots

## Decisions

- **One accounting object for ship slots.** `dispatch_slots.ShipSlots` counts the running local ship units, the live remote claims
  and the ship units started in this cycle. It answers `busy`, `overlap` and `take`. `_schedule`, `_fill`, `preview` and the status
  views all use it, so the rule lives in one place (spec note on `ship_busy_unit`, `_schedule` and the snapshot). ADR, created in
  t8 with `cplat adr add ship-units-run-in-parallel-slots`, amends ADR-088's "One ship unit at a time" consequence.
- **`ship_slots` is a top-level policy key** with default 1 (A1). The effective number is `N = min(ship_slots, effective slots)`, so
  `cplat dispatch slots 1` still means one unit. Without the key every rule gives what it gives today: N is 1, the `ship-busy` detail
  is the one unit id, nothing is reserved (AC-270.2).
- **A landing ship unit counts against `ship_slots`, but not against `slots`.** AC-270.1 counts ship units that are not ended. The
  #1033 rule ("a unit that only lands holds no build slot", spec note) stays unchanged in `du.occupied`.
- **Ship-busy comes before overlap.** A ship candidate is checked for: budget hold (as today), then `ship-busy` (the cap is reached),
  then `overlaps`, then the cost reservation, then the existing free-slot, mode and start steps. A held candidate does not block
  later ship candidates, so a non-overlapping spec further down the queue still starts.
- **Overlap uses the plan files of tasks that are not done** (A2). A running local unit's plan is read from its worktree
  (`<worktree>/docs/specs/<spec>/plan.md`, which has the `done` flags), a candidate's plan from the snapshot (main's plan of an
  approved or building spec). Without a readable plan nothing is held (A3, A9).
- **Remote claims are read from `state.json["claims"]`** (contract below). Spec 265 is not built yet (A8). This design fixes the
  record 265 must write, so AC-270.10 can be built and tested now with claims written by the test. No code of spec 265 is
  written here.
- **Pace lowers new ship starts only (A5).** In mode plan the cycle projects the weekly use at the current burn. When the
  projection passes `weekly_target`, the ship cap falls toward 1. Fix units are not capped this way: the spec's line is about ship
  units (`ship units: 1 of 3 (pace)`).
- **Cost reservation applies only while another ship unit runs** or was started in this cycle. With one ship unit nothing changes
  (AC-270.2). The reservation covers ship units only: fix units are short, and their spend is booked as it grows.
- **Isolation by environment, not by a new store.** Run state, logs, ports, ship state and test-dep maps are already per worktree or
  concurrency-safe (ADR-051, #988, the per-worktree headless log dir). Two things were still shared: the system temp dir (pytest's
  `basetemp`, A4) and git's automatic gc in the common object store. Every unit process gets its own `TMPDIR` and runs git with
  `gc.auto=0` and `maintenance.auto=false`.
- **A shared ref lock is waited out, never removed.** `core.run` retries a git call that failed on a lock in the common git dir
  (`packed-refs.lock`, `refs/**.lock`, `shallow.lock`, `config.lock`) with backoff for up to 30 s (AC-270.6). The stale-lock
  removal of #1155/#1605 stays limited to a worktree's own `index.lock`.
- **The land needs no change (AC-270.5).** `ship land` already merges `origin/main` under the repo merge lock and checks the merged
  head (ADR-089). A hand-written conflict already goes back to the build (spec 266, ADR-166). t5 proves this with two branches and
  touches `land_merge.py` only if the acceptance test shows a gap.
- **Wait hours are run-store follow-ups.** The dispatcher keeps open wait intervals in `state.json["waits"]`. It writes each closed
  interval as a `dispatch-wait` follow-up record. An interval closes when the hold ends, at local midnight, or at the last cycle
  that saw it after a gap of more than 15 minutes. `cplat platform runs report` reads these records (AC-270.9).

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_policy.py` | `ship_slots` key, default 1, checked against `slots` | changed |
| `scripts/cplat/dispatch_slots.py` | `ShipSlots`, plan files, overlap, live claims, pace cap, cost reservation | new |
| `scripts/cplat/dispatch_pace.py` | `Pace.week_burn` (weekly points per hour) | changed |
| `scripts/cplat/dispatch_gate.py` | `Gate.pace` carries the `Pace` object (internal, not in any JSON) | changed |
| `scripts/cplat/dispatch_ready.py` | reason `overlaps`, `hold_overlaps`, `ship_units` | changed |
| `scripts/cplat/dispatch_cycle.py` | `_schedule`, `_fill`, `preview` through `ShipSlots`; `_record` writes `last_cycle.slots.ship` and calls `dispatch_waits.observe` | changed |
| `scripts/cplat/dispatch_view.py` | `slots.ship` in status and plan JSON; `ship units:` line | changed |
| `scripts/cplat/dispatch_waits.py` | open, close and split wait intervals; emit follow-ups | new |
| `scripts/cplat/runs.py` | `dispatch_wait(...)` follow-up helper | changed |
| `scripts/cplat/runs_report.py` | "Parallel ship units (spec 270)" section and `parallel_ships` key | changed |
| `scripts/cplat/dispatch_isolation.py` | `unit_env`, `tmp_dir`, `remove_tmp` | new |
| `scripts/cplat/dispatch_units.py` | `spawn`/`spawn_land` use `unit_env`; `cleanup` removes the tmp dir | changed |
| `scripts/cplat/gitlock.py`, `scripts/cplat/core.py` | `shared_lock` and the 30 s retry | changed |

## Contract

### Policy (`.platform/dispatch.yml`)

```yaml
slots: 4
ship_slots: 2        # integer 1..slots; default 1
```

- `ship_slots` is in `DEFAULTS` (1) and `DEFAULTED_KEYS`. When the key is missing it is listed in `policy.defaulted`.
- An integer outside 1..`slots` (or a bool or non-integer) fails as
  `.platform/dispatch.yml: ship_slots: 5 is not allowed (allowed: an integer 1..4)`.
  `slots` is the file's value (default 1).

### Held reasons

| Reason | Detail | When |
|---|---|---|
| `ship-busy` | the names of the ship holders, joined by `, `, in start order (local unit ids such as `spec-259.1`, then claimed items such as `spec-260`, then items started this cycle) | `len(holders) >= cap` |
| `overlaps` | `<holder>: <p1>, <p2>, <p3>`: the first holder in start order whose files overlap, then up to 3 overlapping paths of the candidate, sorted | not busy, and the candidate's plan files overlap a holder's |

`text(v)` gives `held: overlaps (spec-259.1: scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_ready.py)`. With N = 1 the
`ship-busy` detail is the one unit id, as today. `REASONS` gains `overlaps` after `ship-busy`.

### `dispatch_slots`

```python
@dataclass(frozen=True)
class Holder:
    name: str                      # unit id (local), item (claim or started this cycle)
    item: str                      # spec-259
    source: str                    # "unit" | "claim" | "cycle"
    files: frozenset[str] | None   # plan files of tasks not done; None = no readable plan

@dataclass
class ShipSlots:
    total: int                     # N
    configured: bool               # "ship_slots" not in policy.defaulted
    cap: int                       # 1 <= cap <= total; lowered by pace
    cap_reason: str | None         # "pace" when cap < total, else None
    holders: list[Holder]
    def busy(self) -> str | None                                   # detail of ship-busy, None while len(holders) < cap
    def overlap(self, files: frozenset[str] | None) -> str | None  # detail of overlaps, None without overlap or files
    def take(self, item: str, files: frozenset[str] | None) -> None   # source "cycle"
    def doc(self) -> dict                                          # the JSON object below

def total(policy, state) -> int                                    # min(ship_slots, effective slots)
def build(repo, slug, policy, state, units, gate, *, now=None, read_plans=True) -> ShipSlots
def plan_files(text: str | None) -> frozenset[str] | None          # tasks without `done: true` and without `repo:`; None when unparsable or no tasks
def candidate_files(cand) -> frozenset[str] | None                 # plan_files((cand.spec or {}).get("plan"))
def overlapping(mine: frozenset[str], theirs: frozenset[str], repo: Path | None = None) -> list[str]
def live_claims(slug, now=None) -> list[dict]                      # kind ship, lease_expires_at > now, reported_at null
def pace_cap(pace, total: int, running: int, now) -> tuple[int, str | None]
def estimate_usd(slug, policy, state) -> float | None
def budget_short(slug, policy, state, usage, ships: ShipSlots) -> str | None   # detail of a `budget` hold, None = covered
```

**Overlap of two paths:** they are equal. Or one is a directory entry (it ends in `/`, or `repo/<entry>` is a directory in the
dispatcher's checkout) and the other starts with it plus `/`. Or one has glob characters (`*?[`) and `fnmatch` matches the other.
Entries are normalised: a leading `./` is dropped, and a trailing `/` marks a directory.

**Holder files.** A local unit uses `<worktree>/docs/specs/<spec>/plan.md`. A claim uses `git show refs/remotes/origin/<branch>:docs/specs/<spec>/plan.md`
in the dispatcher's repo (no fetch). If that cannot be read, it uses the snapshot's plan of the spec, else None (A9). With
`read_plans=False` (status) files are not read.

**Pace cap** (mode plan, `gate.pace` set; otherwise `(total, None)`):

```
burn  = pace.week_burn                    # % points per hour; None -> (total, None)
left  = (seven_day.resets_at - now) in hours (> 0)
proj  = seven_day.used + burn * left
if proj <= weekly_target*100: (total, None)
per   = burn / max(1, running)            # running: local units not ended (all kinds)
cap   = clamp(floor((weekly_target*100 - seven_day.used) / (per * left)), 1, total)
-> (cap, "pace" if cap < total else None)
```

`Pace.week_burn` = `(last.used - p0.used) / (last.at - p0.at) * 3600`. Here `p0` is the oldest seven-day history point with the
same `resets_at` (±60 s) taken 1 to 6 hours before `last`. Without such a point, `week_burn` is None.

**Cost reservation** (only when `budget.usd_per_day` is set and `ships.holders` is not empty):

```
est     = budget.per_unit.cost if numeric, else median over the last 7 days of history entries of kind ship
          (each: the sum of ledger usd[unit] over the days), else None
None    -> "daily budget: no estimate of a ship unit's cost yet; one ship unit at a time"
reserve = sum(max(0, est - counted_usd[h.name]) for local holders) + est * (claims + cycle holders)
left    = usd_per_day - usage.usd - reserve
left < est -> f"daily budget: {usd(left)} left after the running ship units, a ship unit needs about {usd(est)}"
```

The candidate is held with reason `budget` and that detail. Nothing is booked.

### Remote claims in `state.json` (to be written by spec 265)

```json
"claims": {"<claim_id>": {"claim_id": "c-…", "item": "spec-260", "key": "spec-260", "kind": "ship",
                          "branch": "feature/260-…", "spec": "260-…", "lease_expires_at": "2026-12-22T18:00:00",
                          "reported_at": null}}
```

A claim counts while `kind == "ship"`, `reported_at` is null and `lease_expires_at` (local ISO time, as `ds.stamp()`) is later than
`ds.now()`. An expired or reported claim counts for nothing, at once (A8).

### `cplat dispatch status` and `plan`

Text (status): after the `slots:` line, `ship units: <k> of <N>`, plus ` (pace)` when `cap_reason == "pace"`. It is shown only when
`configured` is true. Example: `ship units: 1 of 3 (pace)`.

JSON (both `status --json` and `plan --json`, schema stays 1, additive; rows added to `docs/JSON-OUTPUTS.md`):

| Field | Type | Null | Meaning |
|---|---|---|---|
| `slots.ship` | object | no | The ship units against `ship_slots`. |
| `slots.ship.total` | integer | no | The ship units allowed at once (`ship_slots`, at most the slots). |
| `slots.ship.running` | integer | no | The ship units not ended, remote claims included. |
| `slots.ship.claims` | integer | no | Of those, the remote claims under a live lease. |
| `slots.ship.cap` | integer | no | The ship units the cycle allows now, at most `total`. |
| `slots.ship.cap_reason` | string | yes | Why `cap` is below `total`: `pace`; null otherwise. |
| `slots.ship.configured` | boolean | no | True when the policy file sets `ship_slots`. |

`last_cycle.slots.ship` in `state.json` holds the same object (not public).

### Unit environment (`dispatch_isolation`)

```python
def tmp_dir(worktree) -> Path        # Path("/tmp") / f"cplat-{sha1(realpath(worktree)).hexdigest()[:10]}"  (short: socket paths)
def unit_env(worktree, env: dict) -> dict
    # TMPDIR=<tmp_dir>, created mode 0700
    # GIT_CONFIG_COUNT/KEY_i/VALUE_i: append gc.auto=0 and maintenance.auto=false after any entries env already has
def remove_tmp(worktree) -> None     # shutil.rmtree(ignore_errors=True)
```

`spawn` and `spawn_land` pass their env through `unit_env`. `cleanup` calls `remove_tmp` when it removes a worktree.

### Shared git locks (`gitlock`, `core`)

```python
SHARED_LOCK_MAX_WAIT = 30.0
def shared_lock(said: str, cwd) -> str | None
    # "cannot lock ref '<ref>'" or "Unable to create '<path>.lock': File exists" where <path> is not inside the worktree's own git
    # dir (gitlock.git_dir(cwd)); returns the ref or lock path
```

In `core._run`, a failed `git` call with a `shared_lock` match sleeps 1, 2, 4, 8, … s and runs again, while the total wait plus the
next sleep stays within 30 s. Each wait prints one line: `git: <lock> is held by another git process; trying again in <n> s`.
After that the failure is raised as today.

### Wait follow-up record (`runs.dispatch_wait`)

```json
{"schema": 1, "followup": "dispatch-wait", "signature": "dispatch-wait", "run_id": "wait-<12 hex>", "at": "<UTC Z>",
 "repo": "owner/name", "item": "spec-259", "spec": "259-…", "reason": "ship-busy" | "overlaps",
 "from": "<UTC Z>", "to": "<UTC Z>"}
```

`dispatch_waits.observe(slug, held: list[dict], now) -> None`: `held` is `last_cycle.held` of this cycle. State:
`waits[key] = {"item", "spec", "reason", "from", "seen"}` (local ISO times). Behaviour:

- A new hold with reason `ship-busy` or `overlaps` opens a wait.
- A hold that ends, or changes its reason, closes the wait at `now` (a changed reason then opens a new one).
- `now - seen > 15 min` closes the wait at `seen`.
- A wait that crosses local midnight is closed at midnight and opened again there.

Follow-up write failures never stop the cycle.

### `cplat platform runs report --since N`

`aggregate()` adds `parallel_ships`:

```json
{"days": [{"day": "2026-12-21", "shipped": 2, "specs": ["259-…", "260-…"], "mean_running": 1.8,
           "waited_h": {"ship-busy": 3.5, "overlaps": 0.5}}]}
```

There is one row per local day of the window, oldest first.

- `shipped` counts the distinct specs of records with `kind == "dispatch"`, `dispatch.kind == "ship"` and `outcome == "done"`, by
  the local day of `ended_at`.
- `mean_running` is the time-weighted mean of concurrently open ship dispatch records (`[started_at, ended_at or now]`), over the
  seconds of that day in which at least one ran. It is null when none ran.
- `waited_h` sums the `dispatch-wait` follow-ups of the repo, split at local midnight, in hours rounded to 0.1.

Text, after the unattended-ships section:

```
Parallel ship units (spec 270):
  2026-12-21  shipped 2 (259, 260)  at once 1.8  waited ship-busy 3.5 h, overlaps 0.5 h
  2026-12-22  shipped 0  at once –  waited ship-busy 0.0 h, overlaps 0.0 h
```

## Data

- `state.json`: new keys `waits` (open wait intervals) and `claims` (written by spec 265; read here). `last_cycle.slots.ship` is
  added.
- Run store: a new follow-up kind, `dispatch-wait`.
