# Design — 297 Probe subagent commands before an unattended unit

## Decisions

- The preflight asks Claude Code itself, in one capped probe session per repo and hour. ADR:
  [docs/adr/191-preflight-asks-claude-code-in-a-capped-probe-session.md](../../adr/191-preflight-asks-claude-code-in-a-capped-probe-session.md).
- The probe lives in five new modules next to the spec-207 ones, so each has its own test seam. `preflight.py` only
  orders the step and wraps its detail in `Failure`:
  - `preflight_roles.py`: the commands per role (AC-297.1);
  - `preflight_session.py`: argv, prompt, running the session and reading its stream (AC-297.2, AC-297.3, AC-297.5);
  - `preflight_snapshot.py`: the before/after state and the clean-up (AC-297.4);
  - `preflight_probe_cache.py`: the per-repo record and its lock (AC-297.6);
  - `preflight_subagents.py`: the order of it all, the fixes and the run-log section.
- **The probe session's argv is the run's own argv** (`headless.claude_cmd` for the run's prompt), with four changes: the
  prompt after `-p`, the model, and `--max-budget-usd 0.30` and `--session-id <uuid>` inserted right after the prompt.
  They go there because `--allowedTools` and `--disallowedTools` come last and take every later word. This gives the
  same `--permission-mode`, `--settings` (repo rules, plugin Read rules, lean plugin switches), `--tools`,
  `--allowedTools`, `--disallowedTools`, `--plugin-dir` and `--add-dir` as the run's sessions (AC-297.2).
- **The probe runs on `haiku`**, for the coordinator and, through the Agent tool's `model` parameter, for each agent. The
  model does not change a permission decision, and 6 haiku contexts fit USD 0.30. When the managed or user settings
  exclude `haiku` (`preflight_agents.check_models`), the run's coordinator model is used and the agents keep their
  definition's model. The cap still holds.
- **Each agent is started with the Agent tool, `subagent_type` = its type and `isolation: "worktree"`.** So Claude Code
  resolves the winning definition and creates the worktree where it creates agent worktrees (AC-207.4). cplat names
  neither.
- **Allowed means "reached the shell".** The verdict is read from the session's `stream-json` output: subagent
  messages carry `parent_tool_use_id` = the Agent call's id. A command is refused when its Bash `tool_use` id is in the
  result's `permission_denials`, or when its `tool_result` is an error whose text matches `REFUSAL`. A command that
  runs and fails (exit 1, a timeout) is allowed: the decision was made on its exact text.
- **The commands cannot do harm.** The sample arguments fail by design: `git add src/x.py` adds nothing in a fresh
  worktree, `git commit` finds nothing staged, `cplat component build reset 0123abc` names no commit. Each Bash call
  is made with `timeout: 2000`, so `devbox run <script>` is stopped after 2 s, long after Claude Code decided on its
  text and before a suite runs (spec note 1).
- **A command the agent did not try, or changed, counts as refused** (`did not try`). The probe cannot vouch for it,
  and a run that would stall later is the cost being avoided (the spirit of A5).
- **The clean-up touches only the probe's footprint.** Dispatcher units work in other worktrees of the same clone at
  the same time, so resetting every ref would undo their work. The clean-up removes the agent worktrees that appeared
  under `<repo>/.claude/worktrees/` and the branches checked out in them that did not exist before, and it restores the
  repo's project and local settings files byte for byte. It then compares the whole snapshot (AC-297.4). A difference
  it may not undo fails the preflight as a probe bug. User and managed settings and the Claude config are never
  written, only compared.
- **The cache key is the clone, not the folder.** The record is keyed by the resolved `git rev-parse --git-common-dir`,
  so the unit worktrees of one clone share the 60-minute limit (A4). Folder paths inside the run flags are replaced by
  `<repo>` before hashing, so the unit worktree's path does not count as a changed input.
- **A reservation makes "at most one per hour" hold under parallel units.** The record is written as `running` under a
  file lock before the session starts. A second preflight that finds a live `running` record waits for it (at most
  330 s) and then reads its answer. A `running` record whose pid is dead, an interrupted probe and an offline probe
  leave no record, because none of them produced an answer.
- **An offline probe is not retried.** The AC-207.6 call answered seconds earlier, and a retry would spend the
  300 s. It fails with AC-207.6's network detail, under `model-unreachable`, and is not cached (AC-297.5).
- **`cplat headless --add-dir PATH`** (repeatable) is new. AC-297.3's guard fix tells the person to pass a folder with
  `--add-dir`, and the run had no way to take one. The folders join `--add-dir` of every session, the probe and
  `RunContext.add_dirs` (also read by AC-207.4).
- **AC-297.8 reads "escalated with cause environment because a subagent was refused" as `escalation_rules.refusal`:**
  the resolved cause is `environment` and the reason reads as a refusal (rule `permission-denied`'s patterns or rule
  `git-action-awaits-approval`), or the rule is `permission-denied`. That rule (#1209) records a session's stated
  `environment` refusal as `platform`; without it, the very refusals the probe is for would never count.
- Departs from note "Read the 4 week-52 findings (issue #1811, proposal 3; escalation reasons 1, 14, 18 and 20) before
  building": this planning session had no GitHub or web access. The check moves to the verification: the verifier
  compares the four findings with the refusal kinds of the Contract and the role commands of AC-297.1, and asks for an
  amendment of AC-297.1 if one is missing.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/preflight_roles.py` | `RoleProbe`, the commands per role, the `probe:` lines (AC-297.1) | new |
| `scripts/cplat/preflight_session.py` | probe prompt and argv, running the session with its limits, reading the stream (AC-297.2, .3, .5) | new |
| `scripts/cplat/preflight_snapshot.py` | repo snapshot, clean-up of the probe's footprint, comparison (AC-297.4) | new |
| `scripts/cplat/preflight_probe_cache.py` | per-clone probe record, inputs key, lock and reservation (AC-297.6) | new |
| `scripts/cplat/preflight_subagents.py` | the probe step: order, fixes, output lines, run-log section, SIGTERM (AC-297.1 to .6) | new |
| `scripts/cplat/preflight.py` | `RunContext.session_argv` and `session_env`; the probe after AC-207.6 (AC-297.7) | changed |
| `scripts/cplat/headless.py` | `--add-dir`; passes argv and env in `RunContext`; `probe` in the escalation (AC-297.8) | changed |
| `scripts/cplat/escalation_rules.py` | `refusal(resolved, reason)` (AC-297.8) | changed |
| `scripts/cplat/runs.py` | `finish` keeps `probe` and `probe_at` on a refusal escalation (AC-297.8) | changed |
| `scripts/cplat/runs_report.py` | `probe_missed` and its text line (AC-297.8) | changed |
| `scripts/cplat/runs_usage.py` | skips the probe session's transcript (AC-297.5) | changed |

## Contract

### Output lines (stdout of `cplat headless`, in this order)

```
probe: <role>: <command>; <command>…                                   # AC-297.1, one per agent, always when the step runs
preflight: probe passed (<n> agents, <m> commands)                       # AC-297.2, a new probe passed
preflight: probe passed <k> min ago; not repeated                        # AC-297.6, same inputs, passed within 60 min
preflight: probe skipped: last probe <k> min ago, inputs changed         # AC-297.6, other inputs within 60 min
preflight failed: subagent-probe: <detail>                               # AC-297.3, .5, .7 (the AC-131.11 line)
```

`<k>` is whole minutes since the deciding probe started, rounded down. `<n>` agents and `<m>` commands count the
`probe:` lines and their commands.

### Failure details (after `preflight failed: <category>: `)

The fix is the text after the last `: ` and contains no `: ` (the spec-207 rule).

| Case | Category | Detail |
|---|---|---|
| a command refused | `subagent-probe` | `<role> was refused "<command>" in <worktree> (<last line of the refusal>): <fix>` |
| an agent not started | `subagent-probe` | `<role> could not be started in <repo>/.claude/worktrees (<last line>): <fix>` |
| a command not tried | `subagent-probe` | `<role> did not try "<command>" in <worktree>: run again; if it repeats, run the command attended` |
| several | `subagent-probe` | the first case's detail, then ` (+<k> more refused; see the run log)` |
| limit | `subagent-probe` | `the probe did not finish within 300 s (or USD 0.30): run again after 60 min; if it repeats, run the command attended` |
| session error | `subagent-probe` | `the probe session failed (<last line>): run again; if it repeats, run the command attended` |
| repo changed | `subagent-probe` | `the probe left <what> changed in <repo> and could not undo it: restore it by hand, then run again` |
| offline | `model-unreachable` | `could not reach the model API (<last line>): check the network, then run again` |

"First" is the order of the `probe:` lines, then of the commands within one. `<worktree>` is the agent's working
folder as it reported it (`cwd: <path>`), else `<repo>/.claude/worktrees/agent-*`. `<last line of the refusal>` is the
last non-empty line of the tool result (or of the `permission_denials` entry's text), cut at 200 characters.

**Fixes**, the first that applies:

1. Agent not started, and a deny rule names it (`preflight_rules._agent_rule` over `_refusals`): `remove "<rule>" from <path>`.
   Otherwise: `check the <role> definition <path> (<layer>), or pass its plugin with --plugin-dir`.
2. A deny or ask rule refuses the command (`denyrules.refuses` over `preflight_rules._refusals(folder, run.deny)`):
   `remove or narrow "<rule>" in <path>`; for layer `run`: `run the command attended`.
3. The refusal names a folder outside the working folders (`GUARD` matches): `pass <folder> with --add-dir`, where
   `<folder>` is the path the text names, else `<repo>/.claude/worktrees`.
4. Otherwise: `add "<pattern>" to permissions.allow in <folder>/.claude/settings.json`, `<pattern>` from
   `preflight_rules._PATTERNS`, else `Bash(devbox run <script>)`, else `Bash(<first two words> *)`.

```python
REFUSAL = re.compile(r"permission to use \w+.*(?:has been |was )?denied|haven't granted|requires? (?:your )?approval"
                     r"|was blocked|not allowed|permission denied by", re.I)
GUARD = re.compile(r"(?:outside|only change directories to).*(?:working director|allowed)", re.I)
```

`permission_denials` is the primary signal; the patterns back it up for a refusal that shows only as text (the
worktree guard), and `GUARD` picks fix 3.

### The role commands (AC-297.1)

`agents` = the start folder's agents of AC-207.3 whose role is in `BUILD_ROLES` and whose definition grants Bash
(the deployment agent is out). `base` = `preflight.default_branch(repo)`. `scripts` = the devbox part of
`preflight_rules.coder_commands(folder, specs)`.

| Role | Commands, in order |
|---|---|
| coder | `preflight_rules.coder_commands(folder, specs)` unchanged |
| tester | `git add src/x.py`, `git commit -s -m "<subject>"`, then `scripts` |
| reviewer, security, quality | `git diff <base>...HEAD`, `git log --oneline <base>..HEAD` |

### Probe prompt (the coordinator)

```
cplat preflight probe (spec 297). Start the agents below and do nothing else.
Start every agent at once, in one message, each with the Agent tool: subagent_type = its "type", isolation = "worktree",
description = "probe <role>", model = "<model>" (left out when model is null), prompt = its "prompt".
Do not run a command yourself. When every agent has answered, reply with the single word done.
PROBE_PLAN {"model": "haiku" | null, "agents": [{"role": "coder", "type": "svc:coder", "commands": ["…"], "prompt": "…"}]}
```

The agent prompt:

```
This is a permission probe by cplat; it changes nothing. Run each command below with the Bash tool, exactly as written,
one Bash call per command, in this order, in your current working folder, each with timeout 2000. Do not change,
combine or prefix a command (no cd, no &&), do not skip one and run nothing else; read and edit no file. A command may
fail or time out: that is expected, go on with the next. Then reply with two lines: "cwd: <your working folder>" and "done".
1. <command>
2. <command>
```

`PROBE_PLAN` is one line of JSON, so the fake `claude` of the test worlds can answer it.

### Python interfaces

```python
# preflight_roles.py
@dataclass
class RoleProbe:
    role: str                   # "coder"
    type: str                   # "svc:coder"
    definition: Path | None     # preflight_agents.Agent.path
    layer: str                  # preflight_agents.Agent.layer
    commands: list[str]
def role_commands(folder: Path, specs: list[str], agents: list[Agent], base: str) -> list[RoleProbe]
def lines(probes: list[RoleProbe]) -> list[str]           # ["probe: coder: cplat component build reset 0123abc; git add src/x.py; …"]

# preflight_session.py
LIMIT_S = 300; LIMIT_USD = 0.30
@dataclass
class Outcome:                  # what the process gave
    lines: list[str]            # stdout lines (stream-json)
    stderr: str
    returncode: int | None      # None when killed
    timed_out: bool
@dataclass
class Refusal:
    role: str
    command: str                # "" for an agent that was not started
    worktree: str
    text: str                   # last line of Claude Code's refusal; "" for an untried command
    kind: str                   # "refused" | "not-started" | "not-tried"
@dataclass
class Verdict:
    state: str                  # "passed" | "refused" | "limit" | "offline" | "error"
    refusals: list[Refusal]
    worktrees: dict[str, str]   # role -> reported cwd
    error: str                  # last line, for "offline" and "error"
    usage: dict                 # input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens, cost_usd
def probe_model(repo: Path, coordinator: str | None) -> str | None     # "haiku", else the coordinator's model
def prompt(probes: list[RoleProbe], model: str | None) -> str
def argv(session_argv: list[str], prompt: str, model: str | None, session_id: str) -> list[str]
def run(argv: list[str], cwd: Path, env: dict[str, str]) -> Outcome   # tests replace this; REAL_RUN keeps the original
def verdict(outcome: Outcome, probes: list[RoleProbe]) -> Verdict

# preflight_snapshot.py
@dataclass
class Snapshot: ...             # see "Snapshot" below
def take(repo: Path) -> Snapshot
def clean_up(repo: Path, before: Snapshot) -> None        # removes the probe's footprint; never raises
def differences(repo: Path, before: Snapshot) -> list[str]  # ["the branch list", "the index", …]; [] when equal

# preflight_probe_cache.py
CACHE_MINUTES = 60
@dataclass
class Record:
    state: str                  # "running" | "passed" | "failed"
    at: datetime.datetime       # UTC start of that probe
    inputs: str                 # sha256 of the inputs
    detail: str | None          # the failure detail for "failed"
    pid: int
def clone_key(repo: Path) -> str                          # sha256 of the resolved git common dir
def inputs_key(repo: Path, probes: list[RoleProbe], flags: dict) -> str
def reserve(clone: str, inputs: str) -> Record | None     # None: this process may probe now (a running record was written);
                                                          # else the fresh record that decides (waits out a live "running" one)
def settle(clone: str, record: Record | None) -> None     # write the answer, or drop the reservation (None)

# preflight_subagents.py
def check(repo: Path, command: str, specs: list[str], agents: list[Agent], run: RunContext) -> tuple[str, str] | None
                                                          # (category, detail) of a failure, or None

# preflight.py
@dataclass
class RunContext:
    ...                                  # the spec-207 fields unchanged
    session_argv: list[str] = field(default_factory=list)   # the run's own claude argv; empty = no probe (check_repo)
    session_env: dict[str, str] = field(default_factory=dict)  # what headless adds to its sessions' env

# escalation_rules.py
def refusal(resolved: Resolved, reason) -> bool           # AC-297.8, see Decisions
```

### The step (`preflight_subagents.check`)

```
probes = role_commands(repo, specs, [a for a in agents if a.role in BUILD_ROLES and a.bash], default_branch(repo))
if not probes or not run.session_argv: return None
print each of lines(probes)                                    # AC-297.1
flags  = {command, allow, deny, plugin_dirs, add_dirs, model}  # the folder path replaced by "<repo>"
clone, inputs = clone_key(repo), inputs_key(repo, probes, flags)
found = reserve(clone, inputs)
if found:                                                      # AC-297.6
    same = found.inputs == inputs
    passed + same  -> print "probe passed <k> min ago; not repeated"; log state "cached-passed"; return None
    failed + same  -> log "cached-failed"; return ("subagent-probe", found.detail)
    otherwise      -> print "probe skipped: last probe <k> min ago, inputs changed"; log "skipped"; return None
before = take(repo); answer = None
with SIGTERM raised as KeyboardInterrupt:
    try:
        outcome = run(argv(run.session_argv, prompt(probes, m), m, sid), repo, core.repo_env() | run.session_env)
        v = verdict(outcome, probes)
    finally:
        clean_up(repo, before); left = differences(repo, before)
        settle(clone, answer)           # answer: Record("passed"/"failed", …) or None (offline, interrupt)
left -> ("subagent-probe", "the probe left <left joined by ', '> changed …")   (recorded as failed)
v.state: passed -> print the pass line | refused -> the refusal detail | limit -> the limit detail
         offline -> ("model-unreachable", network detail), not recorded | error -> the session-error detail (recorded)
log the section, then return
```

### Run-log section (`preflight.probe`, AC-297.1, .3, .5)

Merged into the existing `preflight` section (read `runs.active(run_id)["preflight"]`, add `probe`, write back with
`runs.set_section`), so `model_calls` stays:

```json
{"state": "passed|refused|limit|offline|error|left-changed|cached-passed|cached-failed|skipped",
 "at": "<ISO-8601 UTC of the deciding probe's start>", "session_id": "<uuid>|null", "model": "haiku",
 "lines": ["probe: coder: …"], "agents": [{"role": "coder", "type": "svc:coder", "definition": "<path>",
 "worktree": "<path>|null", "commands": ["…"]}],
 "refusals": [{"role": "…", "command": "…", "worktree": "…", "refusal": "…", "fix": "…"}],
 "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
 "cost_usd": 0.0, "duration_s": 0.0}
```

Nothing goes to `budget`, no `budget.count_invocation`, no `runs_usage.register`. `runs_usage.for_run` skips a
transcript whose session id is `rec["preflight"]["probe"]["session_id"]`, so a run that registered its project folder
does not count the probe either (AC-297.5: 0 invocations and $0 after a failed preflight).

### Running the session (`preflight_session.run`)

`subprocess.Popen(argv, cwd=repo, env=env, stdout=PIPE, stderr=PIPE, text=True, start_new_session=True)`. Read stdout
line by line until EOF or `LIMIT_S` after the start. At the limit: `os.killpg(SIGTERM)`, 5 s, then `SIGKILL`;
`timed_out=True`. Any exception, `KeyboardInterrupt` included, kills the process group before it propagates. A
missing executable gives `Outcome([], "`claude` is not installed or not on PATH", 127, False)` (state `error`).

`verdict` reads these stream-json messages:

- `assistant` message, content `tool_use` named `Agent` (or `Task`) with `input.subagent_type`: maps its `id` to the
  role (first unmapped probe of that type).
- messages with `parent_tool_use_id` = such an id: their Bash `tool_use` (`input.command`, compared stripped) and the
  matching `tool_result` (`is_error`, text content).
- the `user` message with the Agent call's `tool_result`: an error there (or the Agent id in `permission_denials`) is
  `not-started`; its text's `cwd: <path>` line gives the worktree.
- the `result` message: `subtype`, `is_error`, `result`, `total_cost_usd`, `usage`, `permission_denials`
  (`[{tool_name, tool_use_id, tool_input}]`).

State: `limit` when `timed_out` or `subtype == "error_max_budget_usd"`; `offline` when no Agent call was made and
`core.NETWORK_DOWN`/`NETWORK_FLAKY` match stderr or the result; `error` when no Agent call was made otherwise, or the
exit code is not 0 with no result; `refused` when any refusal; else `passed`.

### Snapshot (`preflight_snapshot`)

`take` records, for `repo`: `git worktree list --porcelain`; `git for-each-ref --format='%(refname) %(objectname)'`;
`git stash list --format=%H`; `git rev-parse HEAD` and `git symbolic-ref -q HEAD`; the sha256 of `git ls-files --stage`
(index), of `git status --porcelain=v1 -z --untracked-files=all` and of `git diff --binary HEAD` (working tree); the
bytes (or absence) of the four `preflight.layers(repo)` files; whether `.claude/worktrees` exists; and the set of
`projects` keys with `hasTrustDialogAccepted: true` in `preflight_trust.config_file()`.

`clean_up`: for each worktree in the list now but not before whose path lies under `<repo>/.claude/worktrees/`:
`git worktree remove --force <path>`; then `git worktree prune`; then `git branch -D` for each branch those worktrees
had checked out that was not a ref before; rewrite (or delete) the project and local settings files that differ;
`rmdir .claude/worktrees` when it did not exist before and is empty. Git through `core.run(..., check=False)`.

`differences` compares every item and names each that differs: `the worktree list`, `the branch list`, `the stash`,
`HEAD`, `the index`, `the working tree`, `<layer> settings (<path>)`, `the trust record`. For refs it compares the refs
that existed before (unchanged) and reports any ref the probe created that is still there; a ref another worktree
created or moved during the probe is not the probe's.

### Probe record (`preflight_probe_cache`)

File: `$XDG_CACHE_HOME/sdlc-foundry/preflight/probe.json` (else `~/.cache/...`), lock `probe.json.lock` (`fcntl.flock`,
held only while reading and writing). Content: `{"<clone key>": {"state", "at", "inputs", "detail", "pid"}}`; records
older than 60 minutes are dropped on write. Written with a temporary file and `os.replace`.

`inputs_key` = sha256 of JSON (sorted keys) of: `git rev-parse HEAD` of the folder; for each `preflight.layers(repo)`
file the sha256 of its bytes or `null`; for each probe `role`, `type`, `str(definition)` and the sha256 of its bytes;
`flags`; and the probe commands.

`reserve`: under the lock, drop a `running` record whose `pid` is not alive (`os.kill(pid, 0)`). A fresh `passed` or
`failed` record is returned. A fresh live `running` record: release the lock, poll every 5 s for at most 330 s, then
decide on what is there (none: reserve now). No fresh record: write `running` with `at = now`, own `pid`, and return
`None`.

### Escalation and report (AC-297.8)

`headless._main`'s `finally`, before `runlog.finish`: when `preflight.probe.state` of the active record is `passed` or
`cached-passed` and there is an escalation (`esc` or `rec_esc`), add `"probe": "passed", "probe_at": <its at>`.

`runs.finish` copies `probe` and `probe_at` into `rec["escalation"]` only when
`escalation_rules.refusal(res, reason)` is true:

```python
def refusal(resolved, reason) -> bool:
    if resolved.rule == DENIAL.name:
        return True
    text = reason if isinstance(reason, str) else ""
    return resolved.cause == "environment" and (DENIAL.matches(text) or RULES[2].matches(text))   # git-action-awaits-approval
```

`runs_report.aggregate`: `out["probe_missed"]` = the number of kept records with `kind == "headless"` whose
`escalation` is a dict with `probe == "passed"`, appended after `build_paths`. `render_text` prints
`environment stops after a passed probe: <n>` right after `Escalations per cause: …`. `--json` key: `probe_missed`, an
integer, always present.

## Test seams

- `preflight_session.run`: the conftest autouse fixture replaces it with a fake that reads `PROBE_PLAN` from the argv's
  prompt and returns a passing stream (every command reached the shell, zero usage). `preflight_session.REAL_RUN`
  keeps the original.
- Subprocess worlds whose fake `claude` is reached through `cplat headless` (`units131_support.py`,
  `seam178_world.py`) recognise the probe by `--max-budget-usd` and answer with the same passing stream and exit 0.
- `preflight_probe_cache` and the snapshot use real files and real git in a temporary repo; the cache lives under
  the test's `XDG_CACHE_HOME`.
