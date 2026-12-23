---
spec_id: 262-the-dispatcher-runs-unattended-on-a
shape: platform
spec_hash: 551e5ce8d713
summary: "Headless runs record plan usage readings from the rate-limit event, one unit runs until the first reading, doctor --unattended checks five rows, and dispatch start refuses a missing credential"
tasks:
  - id: t1
    title: "Readings from a headless run's rate-limit event"
    files: [scripts/cplat/usage_headless.py, scripts/cplat/usage_readings.py, tests/cplat/test_usage_headless.py]
    covers: [AC-262.1, AC-262.3]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Headless sessions and agent calls read the stream-json output"
    files: [scripts/cplat/headless.py, scripts/cplat/headless_stream.py, scripts/cplat/dispatch_agent.py, tests/cplat/test_headless_stream.py]
    covers: [AC-262.1, AC-262.3]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "Pace names the reading's origin and lets one unit run until the first reading"
    files: [scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, tests/cplat/test_210_pace.py, tests/cplat/test_210_pace_module.py]
    covers: [AC-262.2, AC-262.8]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t4
    title: "cplat platform doctor --unattended with its five rows"
    files: [scripts/cplat/unattended.py, scripts/cplat/doctor.py, tests/cplat/test_unattended.py]
    covers: [AC-262.4, AC-262.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: "dispatch start refuses to run with a missing credential"
    files: [scripts/cplat/dispatch.py, tests/cplat/dispatch_world.py]
    covers: [AC-262.6]
    parallel_safe: true
    depends_on: [t4]
    done: true
  - id: t6
    title: "Unattended operation guide and changelog fragment"
    files: [docs/dispatch.md, docs/changelog.d/262-the-dispatcher-runs-unattended-on-a.added.md]
    covers: [AC-262.6, AC-262.7]
    parallel_safe: true
    depends_on: [t4]
    done: true
human_steps:
  - "AC-262.7: on the release candidate, ship one real unit with cplat dispatch start from a Linux container without a terminal, on a subscription, with CLAUDE_CODE_OAUTH_TOKEN and GH_TOKEN only from the environment (cplat platform doctor --unattended green first); add the row to docs/PERFORMANCE.md: date, Claude Code version, headless reading recorded (yes/no, from cplat dispatch plan --json plan.origin), pull request, duration, outcome"
---

# Plan — 262 The dispatcher runs unattended without a session

The contract is [design.md](design.md). Three independent starts (t1 readings, t3 pace, t4 doctor rows); t2 feeds t1's parser from
the session stream, t5 uses t4's credential probes, t6 documents the new flag (the docs check resolves `--unattended`, so it waits
for t4). No plugin or prompt changes, so no plugin version bump and no rules-register entry.

## t1 — Readings from a headless run's rate-limit event

**Files:** scripts/cplat/usage_headless.py, scripts/cplat/usage_readings.py, tests/cplat/test_usage_headless.py
**Covers:** AC-262.1, AC-262.3
**Goal:** a `rate_limit_event` object becomes per-window points in `readings.json` with `"origin": "headless"`; anything invalid records nothing and never raises.

**Implementation notes:**
- `usage_headless.points_of`, `record_event`, `record_stream` exactly as design.md "Rate-limit event → reading" (validation per window, range `now < resetsAt <= now + span + 60`, `used = round(u * 100, 4)`, `CPLAT_SENSOR_NOW` seam).
- `usage_readings.record_points(found, origin)`: the sensor's merge rule under `usage_sensor.lock()`, `last` replaced only by a point not older than it; `origin_of(point)` (absent → `statusline`).
- Do not edit `usage_sensor.py` (spec 210 non-goal); import its constants and helpers.
- Fix the module docstring of `usage_readings` (two writers now).
- Unit tests: one window only, both windows, out-of-range utilization, millisecond `resetsAt`, ISO `resetsAt`, a bool, an older headless point not replacing a newer status line `last`, an unwritable usage dir (no raise).

**Done when:** the AC-262.1 and AC-262.3 acceptance tests that feed events to `usage_headless` pass; `tests/cplat/test_usage_headless.py` and the spec 210 sensor tests pass.

## t2 — Headless sessions and agent calls read the stream-json output

**Files:** scripts/cplat/headless.py, scripts/cplat/headless_stream.py, scripts/cplat/dispatch_agent.py, tests/cplat/test_headless_stream.py
**Covers:** AC-262.1, AC-262.3
**Goal:** every headless session and every dispatcher agent call records the readings its output carries, while the log and the run's ending stay exactly as before.

**Implementation notes:**
- `claude_cmd`: `--output-format stream-json --verbose` instead of `--output-format text`; nothing else changes.
- `headless_stream.Renderer(fh)` with `feed(line)` per the table in design.md "Headless session stream"; every `record_event` call wrapped so a failure never reaches the session.
- `run_once`: `stdout=PIPE`, `stderr` to the log, a daemon pump thread; join it (≤ 10 s) after the process ends, before `=== timed out` or any other write, also on the guard's stop and on exceptions.
- `dispatch_agent.ask`: stream-json flags, `usage_headless.record_stream(stdout)`, answer = last `type: result` line, fallback to `json.loads(stdout)`.
- `retro.py` and `preflight_probe.py` keep their output formats (not dispatcher runs).
- Unit tests: a fixture stream (system, assistant, rate_limit_event, result lines) renders to the result text only and records one reading; plain text lines pass through; a malformed event line is dropped silently; a result without `result` writes nothing.

**Done when:** the AC-262.1 test that runs `cplat headless` with a fake `claude` printing a fixture stream shows `plan.origin == "headless"` in `dispatch plan --json`; the AC-262.3 guard tests pass; the headless, supervisor, usage-limit (spec 184), loop-guard (spec 202) and dispatcher agent (spec 167) tests pass unchanged.

## t3 — Pace names the reading's origin and lets one unit run until the first reading

**Files:** scripts/cplat/dispatch_pace.py, scripts/cplat/dispatch_gate.py, scripts/cplat/dispatch_cycle.py, scripts/cplat/dispatch_view.py, tests/cplat/test_210_pace.py, tests/cplat/test_210_pace_module.py
**Covers:** AC-262.2, AC-262.8
**Goal:** `plan` and `status` name the origin of the reading in use, and with no reading at all one unit runs while the other ready candidates show the first-reading hold.

**Implementation notes:**
- `Pace.origin` from `usage_readings.origin_of` of the newest `last` of the two windows, only for `source` `reading`/`estimate`; `Pace.first_reading` per the order in design.md (limit first, then a window without `last`, then spec 210).
- `doc()` adds `origin` and `first_reading`; no existing key changes.
- `dispatch_gate`: `Gate.first_reading`; constants `FIRST_READING_TEXT = "plan usage unknown: 1 unit until the first reading"`, `FIRST_READING_HELD = "plan usage unknown (waiting for the first reading)"`; no need in first-reading mode.
- `dispatch_cycle._schedule`: in first-reading mode a ready candidate without a free slot is `_held(v, "budget", FIRST_READING_HELD)` instead of queued.
- `dispatch_view.plan_line`: the origin parenthesis on the age part; the first-reading line replaces the line.
- Rewrite `test_no_reading_at_all_holds_starts_and_lists_one_need_per_day_ac_210_7` and the no-reading half of `test_no_calibration_or_no_reading_is_unknown` to the AC-262.8 behaviour (AC-262.8 supersedes that clause); keep the stale-without-calibration tests as they are.

**Done when:** the AC-262.2 and AC-262.8 acceptance tests pass, plus every spec 210 test (pace, gate, filler, cost, limit seam).

## t4 — cplat platform doctor --unattended with its five rows

**Files:** scripts/cplat/unattended.py, scripts/cplat/doctor.py, tests/cplat/test_unattended.py
**Covers:** AC-262.4, AC-262.5
**Goal:** one command tells whether `cplat` can run unattended here: exactly five ok/fail rows, a fix line per failure, exit 0 only when all pass.

**Implementation notes:**
- `unattended.rows(repo)` builds the five rows of design.md in order with `doctor.check`; statuses only `ok`/`fail`.
- GitHub row: one `ghapp.api` request per candidate (`GET /user` with the token, `GET /app` with the app JWT from `ghapp.jwt`), stop at the first success; reasons name variables, never values.
- State row: `mkdir -p`, write and remove `.doctor-unattended-<pid>`; nothing else is written.
- Notification row: `notify_config.load`, `used_channels`, the slack/email usability rules of `notify_config.doctor_checks`.
- Budget row: `dispatch_policy.load(repo, require_file=True, require_budget=True)` and the plan/OAuth rule.
- `stored_claude_login`, `stored_gh_login`, `start_missing` as in design.md "dispatch start credentials" (used by t5).
- `doctor.main`: `--unattended` runs only `unattended.rows`, prints the row/fix lines (or the JSON array) and nothing else; without the flag nothing changes.
- Unit tests: each row ok and fail, a credential value never in the output, no subprocess named `claude` or `gh` started.

**Done when:** the AC-262.4 and AC-262.5 acceptance tests pass, plus the existing doctor tests.

## t5 — dispatch start refuses to run with a missing credential

**Files:** scripts/cplat/dispatch.py, tests/cplat/dispatch_world.py
**Covers:** AC-262.6
**Goal:** `cplat dispatch start` with neither the variable nor a stored login exits 1 naming the variable; with credentials only from the environment it runs as today.

**Implementation notes:**
- In `dispatch._run`, for verb `start` (loop, `--once`, `--detach`), call `unattended.start_missing()` first and raise the PlatformError of design.md when it is non-empty; `_start` and `_restart` stay unchanged (test_1546 calls `_start` directly).
- `dispatch_world.World.__init__`: add fake `CLAUDE_CODE_OAUTH_TOKEN` and `GH_TOKEN` values to the env it sets, so the existing dispatcher tests pass the check.

**Done when:** the AC-262.6 acceptance tests pass, plus every test that uses the dispatcher world (specs 167, 184, 193, 196, 202, 210, 245) and test_1546.

## t6 — Unattended operation guide and changelog fragment

**Files:** docs/dispatch.md, docs/changelog.d/262-the-dispatcher-runs-unattended-on-a.added.md
**Covers:** AC-262.6, AC-262.7
**Goal:** an owner can set up and prove an unattended run from the docs; the change has its changelog entry.

**Implementation notes:**
- docs/dispatch.md, Mode plan: readings come from the status line or from headless runs (newest wins), the origin in the plan line, the first-reading rule replacing the no-reading clause.
- New section "Run unattended": `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) and `GH_TOKEN` in the environment, a non-desktop channel in `notify.yaml`, `cplat platform doctor --unattended`, then `cplat dispatch start`; a Linux container works the same (no machine or container checks: they belong to whatever runs it).
- Plan usage sensor section: headless units now write readings too (the sentence that they do not is wrong after this spec).
- Changelog fragment per docs/changelog.d/README.md.

**Done when:** `devbox run quality` passes (the docs check resolves `cplat platform doctor --unattended`); AC-262.7 is closed by the human step after the release candidate.
