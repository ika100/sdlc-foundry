# Design — 262 The dispatcher runs unattended without a session

## Decisions

- **Headless sessions run with `--output-format stream-json --verbose`, and cplat renders the stream back to today's text log.**
  The rate-limit event exists only in the stream (spec note 1). `headless.run_once` reads the session's stdout line by line: a
  `result` event writes its `result` text plus a newline to the log, which is exactly what `--output-format text` printed; a
  `rate_limit_event` becomes a reading; every other event is dropped; a line that is not a JSON object with a `type` is written
  unchanged. So `last_message`, the usage-limit detection (spec 184), the stop gate and every fake `claude` of the tests see the
  same log as before (AC-262.3). This holds for every headless session, not only the dispatcher's, so it gets an ADR
  (slug `headless-sessions-stream-json`, created with `cplat adr add`).
- **The dispatcher's agent calls** (`dispatch_agent.ask`) also switch to `stream-json --verbose`: the answer is the last `result`
  event; when stdout holds no such line it is parsed as one JSON document as today (so a `--output-format json` fake still works).
- **One store, newest wins (A2, A3).** Headless readings go to the sensor's `readings.json`, under the same lock and history rule,
  with `"origin": "headless"` on each point. A point without `origin` is a status line reading. A headless point replaces `last`
  only when it is not older than the `last` already there. The 30-minute freshness is unchanged.
- **The sensor file stays as it is** (non-goal AC-210.5): `usage_sensor.py` is not edited, so an installed copy needs no refresh.
  The headless writer lives in `usage_readings.py` and reuses `usage_sensor.lock`, `write_json_atomic`, `HISTORY_GAP` and
  `HISTORY_KEEP`. This is a second writer of the format; the module docstring of `usage_readings` drops "one writer".
- **The origin is an extra field (A4):** `plan.origin` in the JSON and a parenthesis in the text line; `source` keeps its
  four values of AC-210.2.
- **First reading (AC-262.8):** while at least one of the two windows has never had a reading, the pace has no hold, allows 1
  running unit, and marks `first_reading`. The `plan usage unknown` need (spec 210) is raised only by the stale-without-calibration
  hold, which stays as it is. The spec 210 test of the superseded no-reading clause is rewritten to AC-262.8.
- **Doctor's unattended check is a flag:** `cplat platform doctor --unattended` (spec note 3). It runs only its five rows,
  in their own module, so doctor without the flag is untouched.
- **`dispatch start` checks credentials before anything else** (AC-262.6), in `dispatch._run`, not in `_start`, so the
  restart path (#1546) and its tests do not change. A credential counts when its variable is set *or* a stored login exists:
  a laptop that logged in interactively keeps working, and a container with neither fails fast.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/usage_headless.py` | parse a `rate_limit_event` into window points; record them; scan a whole stdout | new |
| `scripts/cplat/usage_readings.py` | `record_points(found, origin)`: the merge into `readings.json`; `origin_of(point)` | changed |
| `scripts/cplat/headless_stream.py` | `Renderer`: stream-json lines → today's text log, readings on the side | new |
| `scripts/cplat/headless.py` | `claude_cmd` asks for `stream-json --verbose`; `run_once` pumps stdout through the renderer | changed |
| `scripts/cplat/dispatch_agent.py` | `ask` reads the stream (or one JSON document) and records readings | changed |
| `scripts/cplat/dispatch_pace.py` | `Pace.origin`, `Pace.first_reading`; first-reading rule; `doc` adds two keys | changed |
| `scripts/cplat/dispatch_gate.py` | `Gate.first_reading`; texts `FIRST_READING_TEXT`, `FIRST_READING_HELD` | changed |
| `scripts/cplat/dispatch_cycle.py` | in first-reading mode a ready candidate without a slot is held, not queued | changed |
| `scripts/cplat/dispatch_view.py` | plan line with origin; the first-reading line | changed |
| `scripts/cplat/unattended.py` | the five rows; the stored-login probes; `start_missing()` | new |
| `scripts/cplat/doctor.py` | `--unattended` flag and its output | changed |
| `scripts/cplat/dispatch.py` | `start` refuses to run with a missing credential | changed |

## Contract

### Rate-limit event → reading (AC-262.1, AC-262.3)

Input: one stdout line of a headless run that parses as a JSON object with `"type": "rate_limit_event"`:

```json
{"type": "rate_limit_event",
 "rate_limit_info": {"unifiedWindows": {
   "five_hour": {"utilization": 0.42, "resetsAt": 1766412000},
   "seven_day": {"utilization": 0.31, "resetsAt": 1766880000}}}}
```

Per window (`five_hour`, `seven_day`), independently:

- `utilization`: a number (not a bool), `0 <= u <= 1`. Else the window is skipped.
- `resetsAt`: Unix seconds as a number (not a bool), or an ISO-8601 string with a zone offset. It must satisfy
  `now < resetsAt <= now + span + 60`, where span is 5 h (`five_hour`) or 7 days (`seven_day`). Else the window is skipped.
  (A millisecond value fails this range, so a unit change of the undocumented field records nothing rather than a wrong reading.)
- A valid window becomes the point `{"at": now, "used": round(u * 100, 4), "resets_at": <epoch seconds>, "origin": "headless"}`.

`now` is `float(os.environ["CPLAT_SENSOR_NOW"])` when set (the seam spec 210's sensor already has), else `time.time()`, taken
when the line is read. No valid window: nothing is written. A missing `rate_limit_info`, a non-object, a JSON error, an
`OSError` writing the file: nothing is written, nothing is printed, the run goes on (AC-262.3).

```python
# usage_headless.py
def points_of(event: object, now: float) -> dict[str, dict]      # {} when nothing valid
def record_event(event: object, now: float | None = None) -> bool  # True when a point was written; never raises
def record_stream(text: str, now: float | None = None) -> int      # every rate_limit_event line of a whole stdout; windows written

# usage_readings.py
def record_points(found: dict[str, dict], origin: str) -> None     # never raises
def origin_of(point: dict | None) -> str | None                    # "headless" | "statusline" | None
```

`record_points` under `usage_sensor.lock()`: per window in `found`, `last` is replaced when `found[w]["at"] >= last["at"]`
(or there is no `last`); the point joins `history` by the sensor's rule (changed `used` or `resets_at`, or the previous entry is
`HISTORY_GAP` old); history older than `HISTORY_KEEP` is dropped; a window not in `found` is left alone; `schema` stays 1.

### Headless session stream (AC-262.1, AC-262.3)

`claude_cmd(...)` emits `--output-format stream-json --verbose` in place of `--output-format text`; nothing else in the command
changes. `run_once` starts the session with `stdout=PIPE`, `stderr=<log>`, and a daemon thread runs
`headless_stream.Renderer(log_fh).feed(line)` for each stdout line, flushing after each write. After the process ends (also on
timeout, loop-guard stop or exception) the thread is joined (10 s at most) before anything else writes to the log.

| stdout line | written to the log |
|---|---|
| JSON object, `type == "result"`, `result` is a string | `result` + `"\n"` |
| JSON object, `type == "result"`, no string `result` | nothing |
| JSON object, `type == "rate_limit_event"` | nothing; `usage_headless.record_event(obj)` |
| JSON object with any other `type` | nothing |
| anything else (plain text, a JSON value without `type`) | the line unchanged |

### Agent calls (AC-262.1)

`dispatch_agent.ask` runs `claude -p <prompt> --output-format stream-json --verbose --max-turns 8 --model <m> --allowedTools …`.
It calls `usage_headless.record_stream(stdout)`, then takes as the answer the last line that is a JSON object with
`type == "result"`; without such a line, `json.loads(stdout)` as today. Errors, tokens and cost are read from that object as today.

### `plan` / `status` (AC-262.2, AC-262.8)

The `plan` object of `plan --json` and `status --json` keeps every key of AC-210.2 and adds:

| key | values |
|---|---|
| `origin` | `"headless"` or `"statusline"`: the origin of the newest `last` point of the two windows, when `source` is `reading` or `estimate`; else `null` |
| `first_reading` | `true` while at least one window has never had a reading and no usage limit holds; else `false` |

Text line (`plan_line`), only the age part changes:

- `source: reading`: `· reading 4 min old (headless run)` or `· reading 4 min old (status line)`
- `source: estimate`: `· estimate from a reading 34 min old (headless run)` / `(status line)`
- `source: limit`: unchanged (`usage limit until 15:45`)
- `source: unknown`, `first_reading: false`: unchanged (`plan usage: unknown (install the sensor and open an interactive session)`)
- `first_reading: true`: the whole line is `plan usage unknown: 1 unit until the first reading`

First-reading mode (AC-262.8), in this order of the pace:

1. An active usage limit (`limit.json`, AC-210.8) holds as today; `first_reading` is `false`.
2. Either window without any `last` point: `hold = None`, `max_running = 1`, `source = "unknown"`, `first_reading = True`,
   `filler = False`, both windows `used: null`. Starts are allowed; the gate's band is 1 slot. The USD and token caps of mode
   plan still apply after the pace (gate order unchanged).
3. Otherwise as spec 210 (fresh → pace by it; stale without calibration → `hold = ("plan usage unknown", UNKNOWN_TEXT)` and its need).

In first-reading mode `_schedule` holds every ready candidate that finds no free slot with reason `budget` and detail
`plan usage unknown (waiting for the first reading)`, so `plan` and `status` show
`held: plan usage unknown (waiting for the first reading)`. The candidate that takes the one slot shows as today (`ready`, `slot 1`).
`starts.allowed` is `true`, `starts.text` `null`; no `budget` need is raised for it.

### `cplat platform doctor --unattended [--json] [--repo DIR]` (AC-262.4, AC-262.5)

Runs only the five rows below, in this order; no other doctor check, no model call, no `gh` call. Text output is exactly five row
lines, each followed by one `fix:` line when it fails, and nothing else:

```
ok    claude credential: CLAUDE_CODE_OAUTH_TOKEN is set
fail  github credential: no authenticated GitHub user or app (GH_TOKEN unset; GITHUB_TOKEN rejected (HTTP 401); no GitHub App credentials)
      fix: export GH_TOKEN=<token with contents, pull requests and issues write>, or run cplat platform app setup
ok    state directory: /home/u/.local/state/sdlc-foundry is writable
ok    notification channel: github
ok    budget mode: budget.mode: plan
```

Row line: `f"{status:<5} {name}: {detail}"`; fix line: `f"      fix: {fix}"`. `--json` prints a JSON array of exactly five objects
`{"status": "ok" | "fail", "name": str, "detail": str, "fix": str | null}` (`fix` null when ok). Exit 0 when all five are `ok`,
else 1. No row ever contains a credential's value.

| name | ok when | fail detail / fix |
|---|---|---|
| `claude credential` | `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` non-empty (detail names the one used, OAuth first) | `neither CLAUDE_CODE_OAUTH_TOKEN nor ANTHROPIC_API_KEY is set` / `run claude setup-token where a browser is, then export CLAUDE_CODE_OAUTH_TOKEN=<token>` |
| `github credential` | the first candidate that authenticates, one request each, in order: `GH_TOKEN` then `GITHUB_TOKEN` → `GET /user` 200 with `login` (detail `GH_TOKEN authenticates as <login>`); `PLATFORM_APP_ID` + `PLATFORM_APP_PRIVATE_KEY` → app JWT → `GET /app` 200 (detail `the GitHub App <slug> authenticates`); the host's stored App of the repo's origin owner (`ghapp.stored`) → `GET /app` 200 | `no authenticated GitHub user or app (<one reason per candidate>)` / as in the example |
| `state directory` | `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry` can be created (`mkdir -p`) and a file `.doctor-unattended-<pid>` in it written and removed | `<path> cannot be created or written: <error>` / `make <path> writable, or set XDG_STATE_HOME to a writable directory` |
| `notification channel` | `notify.yaml` loads and at least one of `github`, `slack`, `email` is in use (`instant` or `digest` for some event) and usable: `github` always; `slack` with `slack.channels` and a webhook for each; `email` with `to`, `from`, `host`. Detail: the usable channels, comma-separated | `only desktop is in use` or `notify.yaml: <error>` or `slack is in use but has no webhook for #x` / `set an event to instant on github, slack or email in <notify.yaml path> (docs/console.md, notifications)` |
| `budget mode` | `dispatch_policy.load(repo, require_file=True, require_budget=True)` succeeds and, in mode `plan`, `CLAUDE_CODE_OAUTH_TOKEN` is set. Detail `budget.mode: <mode>` | the PlatformError text / its hint (else `cplat dispatch setup`); or `budget.mode: plan needs CLAUDE_CODE_OAUTH_TOKEN: an API key has no plan limits to pace by` / `export CLAUDE_CODE_OAUTH_TOKEN=<token from claude setup-token>, or set budget.mode: cost` |

GitHub requests go through `ghapp.api` (the seam tests replace); a connection error is the candidate's reason `unreachable`.

```python
# unattended.py
def rows(repo: Path) -> list[dict]                 # exactly five doctor.check(...) dicts, statuses "ok" | "fail"
def stored_claude_login() -> bool                  # seam
def stored_gh_login() -> bool                      # seam
def start_missing() -> list[tuple[str, str]]       # (variable, why) per missing credential, [] when none
```

### `cplat dispatch start` credentials (AC-262.6)

Before `start` (loop, `--once`, `--detach`) loads anything, `unattended.start_missing()`:

- Claude: missing when `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` are unset and `stored_claude_login()` is false →
  `("CLAUDE_CODE_OAUTH_TOKEN", "no Claude credential in the environment and no stored login")`.
  `stored_claude_login()`: `${CLAUDE_CONFIG_DIR:-~/.claude}/.credentials.json` exists; on macOS with `CLAUDE_CONFIG_DIR` unset,
  also `security find-generic-password -s "Claude Code-credentials"` exits 0 (no `-w`: the value is never read); on macOS with
  `CLAUDE_CONFIG_DIR` set, true (a laptop is never stopped by a probe it cannot make).
- GitHub: missing when `GH_TOKEN` and `GITHUB_TOKEN` are unset and `stored_gh_login()` is false →
  `("GH_TOKEN", "no GitHub credential in the environment and no gh login")`.
  `stored_gh_login()`: `${GH_CONFIG_DIR:-${XDG_CONFIG_HOME:-~/.config}/gh}/hosts.yml` parses to a non-empty mapping.

A non-empty result raises `PlatformError("missing credential: <VAR> (<why>)[; <VAR> (<why>)]",
"export <VAR>=<value> (cplat platform doctor --unattended shows every row)")`: `cplat` prints it on stderr and exits 1. No
prompt, no wait, no cycle runs. Nothing else in `start` changes; `start` makes no network call for this.

The unattended path itself (AC-262.6) needs no other change: units already run `claude -p` without a terminal, and needs already
go to the channels of `notify.yaml`. The dispatcher world of the tests sets fake `CLAUDE_CODE_OAUTH_TOKEN` and `GH_TOKEN` so its
existing tests pass the new check.

## Data

`readings.json` (spec 210) points gain an optional `"origin": "headless"`; absent means `statusline`. No other file changes.
