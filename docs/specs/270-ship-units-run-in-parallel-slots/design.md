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
- **Remote claims are read through `dispatch_claims`** (contract below), the claim store of spec 265, which is on `main`: one file
  per claim, `<base>/claims/<claim_id>.json`. This design only reads it. `state.json` has no `claims` key.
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
- **The host check is one module, read once per scheduling pass (AC-270.11).** `host_load.read(policy)` reads the 5-minute load
  average and the free memory the first time a pass reaches a start (a free slot, no gate hold, the ship checks passed), so a pass
  that starts nothing reads nothing. Its verdict holds for the rest of the pass: the candidate that would have started is held
  `host busy`, the later ready items stay in the queue without a start and without an agent call (premise, mode). The check runs
  before the agent calls, so a busy host costs no tokens. It applies to every start, the filler window's too (`_fill`): the
  spec says "ship or fix", and a filler task or draft loads the host the same way. Running units are never touched.
- **The host limits are policy keys under `host`** (`max_load`, `min_free_memory`), because the dispatcher already reads its limits
  from `.platform/dispatch.yml` and the hold is a dispatcher decision. `max_load: null` (the default) means the number of CPU
  cores of the machine the cycle runs on. `min_free_memory` is a number of GiB; `0` turns the memory check off.
- **Free memory is "available" memory, not "free" pages.** Linux: `MemAvailable` from `/proc/meminfo`. macOS: (free + inactive +
  speculative) pages of `vm_stat` times its page size, because macOS keeps "free" near zero by caching. Where neither can be read
  the memory part is unknown: it never holds a start, and the line shows `? GiB free`.
- **The test worker budget is host-wide, so it lives with the run registry, not in a repo's policy (AC-270.12).** `quiet_limit`
  already keeps one registry of live test runs per user in `/tmp` (#1633), shared by every repo and worktree of the machine. Each
  entry now records the workers its run took. A new run takes `share = max(1, budget // live runs)` (this one included) when
  `budget - workers taken by the others >= share`; otherwise it waits, polling every 5 s, and after 10 minutes starts with 1
  worker. The budget is `$CPLAT_TEST_WORKER_BUDGET` when set to an integer >= 1, else the number of CPU cores. The floor of 4
  workers of #1633 goes: it let 4 runs take 16+ workers on 12 cores (A10).
- **`quality` and `ci` take a share too.** `cplat quiet` registers and sizes `test-fast`, `quality` and `ci` the same way and passes
  the share as `TEST_FAST_WORKERS`; a script that starts pytest-xdist reads it (`test-fast` already does, `scripts/ci-local.sh`
  does after this change). Template recipes run pytest without xdist (one process), so they need no change and count as runs
  that take their share.
- **A run is not "hung" while its test log grows.** `quiet_limit.wait_until` gets the log path and keeps the time the log or the
  progress file last grew. A `Hung` verdict needs the test past its time and no growth for that same time; a `Stalled` verdict
  counts from the later of the last test end and the last growth. The 3-hour ceiling of a detached run stays the backstop. The
  in-process backstop of `scripts/pytest_limit/platform_test_limit.py` (120 s + 30 s per test) stays as it is: it is synced into
  every template, and with the worker budget a test's wall time stays near its idle time.
- **The worker wait comes before the run's deadline.** The claim happens before `quiet` sets `began` and the give-up deadline, so a
  10-minute wait for a share never eats the 9-minute cap of a foreground run.
- ADR, created in t15 with `cplat adr add host-load-cap-and-test-worker-budget`, records the host hold and the shared worker budget:
  both outlive this spec and apply to every repo on a machine.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/dispatch_policy.py` | `ship_slots` key, default 1, checked against `slots`; `host.max_load`, `host.min_free_memory` | changed |
| `scripts/cplat/dispatch_slots.py` | `ShipSlots`, plan files, overlap, live claims, pace cap, cost reservation | new |
| `scripts/cplat/dispatch_pace.py` | `Pace.week_burn` (weekly points per hour) | changed |
| `scripts/cplat/dispatch_gate.py` | `Gate.pace` carries the `Pace` object (internal, not in any JSON) | changed |
| `scripts/cplat/dispatch_ready.py` | reason `overlaps`, `hold_overlaps`, `ship_units` | changed |
| `scripts/cplat/dispatch_cycle.py` | `_schedule`, `_fill`, `preview` through `ShipSlots`; `_record` writes `last_cycle.slots.ship` and calls `dispatch_waits.observe`; the `host busy` hold | changed |
| `scripts/cplat/dispatch_view.py` | `slots.ship` in status and plan JSON; `ship units:` line; `host` in status JSON and the `host:` line | changed |
| `scripts/cplat/dispatch_waits.py` | open, close and split wait intervals; emit follow-ups | new |
| `scripts/cplat/runs.py` | `dispatch_wait(...)` follow-up helper | changed |
| `scripts/cplat/runs_report.py` | "Parallel ship units (spec 270)" section and `parallel_ships` key | changed |
| `scripts/cplat/dispatch_isolation.py` | `unit_env`, `tmp_dir`, `remove_tmp` | new |
| `scripts/cplat/dispatch_units.py` | `spawn`/`spawn_land` use `unit_env`; `cleanup` removes the tmp dir | changed |
| `scripts/cplat/gitlock.py`, `scripts/cplat/core.py` | `shared_lock` and the 30 s retry | changed |
| `scripts/cplat/host_load.py` | `HostLoad`: 5-minute load, available memory, the `host busy` verdict and the status line | new |
| `scripts/cplat/quiet_limit.py` | worker budget, `claim_workers`, workers recorded per run; growth-aware `Hung`/`Stalled` | changed |
| `scripts/cplat/quiet.py` | `test-fast`, `quality`, `ci` claim a worker share; `wait_until` gets the log | changed |
| `scripts/ci-local.sh` | pytest uses `-n "${TEST_FAST_WORKERS:-auto}"` | changed |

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
def live_claims(slug, now=None) -> list[dict]                      # dispatch_claims.live(): kind ship, status BUILDING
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

### Remote claims (the claim store of spec 265)

`live_claims(slug, now)` returns the records of `dispatch_claims.live(slug, now)` with `kind == "ship"` and
`status == dispatch_claims.BUILDING`. The record is the one in spec 265's design.md, Data; read here are `claim_id`, `item`, `key`,
`kind`, `status`, `branch` and `spec`.

- `dispatch_claims.live` compares the lease (it carries the dispatcher's UTC offset) with `now` and leaves out an expired one, so an
  expired claim counts for nothing, at once (A8). The lease is not compared a second time here.
- A reported claim has left the status `BUILDING`, so it counts for nothing (AC-270.10 "not yet reported"), although
  `dispatch_claims.live` still lists a landing one.
- Tests write claims with `dispatch_claims.update`, never into `state.json`. The acceptance test of AC-270.10 was written for the old
  place: its setup changes through a spec correction, its assertions stay.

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

### Host policy keys (AC-270.11)

```yaml
host:
  max_load: 10          # number > 0, or null (default): the machine's CPU cores
  min_free_memory: 4    # GiB, number >= 0 (default 4); 0 turns the memory check off
```

- `DEFAULTS["host"] = {"max_load": None, "min_free_memory": 4}`; `DEFAULTED_KEYS` gains `host.max_load` and
  `host.min_free_memory`. Unknown keys under `host` fail as the other mappings do (`unknown key (allowed: max_load, min_free_memory)`).
- Bad values fail as `.platform/dispatch.yml: host.max_load: 0 is not allowed (allowed: a number > 0 or null)` and
  `.platform/dispatch.yml: host.min_free_memory: -1 is not allowed (allowed: a number >= 0 (GiB))`. A bool is never a number.

### `host_load` (AC-270.11)

```python
PROBE_ENV = "CPLAT_HOST_PROBE"        # test seam: "<load5>,<free GiB>" ("?" for an unknown free memory) replaces both readings

def cpus() -> int                     # seam: os.cpu_count() or 1
def load5() -> float                  # seam: os.getloadavg()[1]; 0.0 where it is missing
def free_gib() -> float | None        # seam: Linux MemAvailable, macOS vm_stat (free+inactive+speculative) * page size; None unknown

@dataclass(frozen=True)
class HostLoad:
    load: float                       # 5-minute load average
    max_load: float                   # policy host.max_load, else cpus()
    free_gib: float | None
    min_free_gib: float               # policy host.min_free_memory
    def busy(self) -> str | None      # the hold detail, None when a start may go ahead
    def line(self) -> str             # the status line
    def doc(self) -> dict             # the JSON object below

def read(policy) -> HostLoad
```

- **Busy** when `load >= max_load`, or when `free_gib is not None and min_free_gib > 0 and free_gib < min_free_gib`.
- **Numbers in text:** `load` with one decimal; `max_load` with `:g` (12 → `12`, 9.5 → `9.5`); `free_gib` with one decimal, or `?`
  when unknown.
- `busy()` → `load 14.2 of 12, 3.1 GiB free`; the held verdict's `text()` is
  `held: host busy (load 14.2 of 12, 3.1 GiB free)` (reason `host busy`, like `filler only` not in `REASONS`: it is set while
  slots are assigned, never by `judge`).
- `line()` → `host: load 3.2 of 12, 18.4 GiB free`.

**Cycle** (`_schedule`, `_fill`; `act` True and False alike, so `plan --json` shows the hold): a candidate that passed the budget
hold, `ship-busy`, `overlaps` and the cost reservation, finds a free slot and no gate hold, reads the host (once per pass). When
`busy()` is set it is held `host busy` with that detail, no premise or mode call is made, and every later candidate of the pass,
regular or filler, gets no start and stays in the queue (`ready`, `slot` null). Running units are left alone.

**Status** (`cplat dispatch status`): the line `host: load <l> of <max>, <m> GiB free` after the `slots:` line (after
`ship units:` when that is shown), always. `status --json` adds (schema stays 1, additive; rows in `docs/JSON-OUTPUTS.md`):

| Field | Type | Null | Meaning |
|---|---|---|---|
| `host` | object | no | The machine's load against the host limits of the policy. |
| `host.load` | number | no | The 5-minute load average, one decimal. |
| `host.max_load` | number | no | `host.max_load` of the policy, else the CPU cores. |
| `host.free_gib` | number | yes | The available memory in GiB, one decimal; null when it cannot be read. |
| `host.min_free_gib` | number | no | `host.min_free_memory` of the policy (GiB). |
| `host.busy` | boolean | no | True when a cycle would hold a start as `host busy` now. |

### Test worker budget (`quiet_limit`, `quiet`; AC-270.12)

```python
BUDGET_ENV = "CPLAT_TEST_WORKER_BUDGET"   # an integer >= 1; anything else is ignored
WAIT_CAP_SECONDS = 600                    # seam: tests lower it
WAIT_POLL_SECONDS = 5.0                   # seam
pause = time.sleep                        # seam
SHARED_SCRIPTS = ("test-fast", "quality", "ci")

def budget() -> int                       # $CPLAT_TEST_WORKER_BUDGET, else cpus()
def share(runs: int) -> int               # max(1, budget() // runs)
def claim_workers() -> int                # register this run, wait for its share (at most WAIT_CAP_SECONDS), record and return it
def workers() -> int                      # share(active_runs()): what a run would take now (kept for callers)
```

- **Registry entry:** the file `runs_dir()/<pid>` holds the run's workers as a decimal integer, `0` while it waits. An empty or
  unreadable entry (an older cplat) counts as `share(live runs)`. Dead pids are removed as today.
- **`claim_workers`:** write `0`; loop: `n = active_runs()`, `want = share(n)`, `taken` = the sum of the other live entries; when
  `budget() - taken >= want`, write `want` and return it. After `WAIT_CAP_SECONDS` of waiting, write `1` and return 1. The first
  wait prints one line to stdout:
  `test workers: waiting for a share (<taken> of <budget> taken by <n-1> other runs; starting with 1 worker after 10 min at the latest)`;
  a run that started after the cap prints `test workers: waited 10 min; starting with 1 worker`.
- **`quiet`:** for a script in `SHARED_SCRIPTS`, `claim_workers()` runs before the deadline is set; the share goes to the script as
  `TEST_FAST_WORKERS=<n>` (through `with_env`, as today for test-fast); `unregister_run()` runs in `finally`. `quality` and `ci`
  keep their plain run otherwise (no progress plugin, no hung watch).
- **`scripts/ci-local.sh`:** `pytest tests/cplat -q -n "${TEST_FAST_WORKERS:-auto}" $selection`.

**Growth-aware watch:** `wait_until(proc, deadline, watch=None, *, stall=None, progress=None, log=None)`. Each poll compares the
sizes of `log` and `progress` with the last ones seen and keeps `grew_at` (monotonic, initialised at the start of the wait).

```
hung    = the first running test past its `after` (as today)  and  now - grew_at >= after
stalled = now - max(last_end, grew_at) >= stall
```

Messages, exit codes (124) and the stack dump stay as they are.

## Data

- `state.json`: new key `waits` (open wait intervals). `last_cycle.slots.ship` is added.
- `<base>/claims/<claim_id>.json` (spec 265): read only, through `dispatch_claims`.
- Run store: a new follow-up kind, `dispatch-wait`.
- The test run registry (`/tmp/cplat-test-fast-runs-<uid>/<pid>`): each entry now holds the run's worker count.
