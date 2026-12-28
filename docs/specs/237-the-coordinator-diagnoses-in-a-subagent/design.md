# Design — 237 The coordinator diagnoses in a subagent and releases a system in one call

## Decisions

- **Diagnosis is a shared agent, `shared:diagnose` (Sonnet, read-only tools), named by one rule sentence in each prompt of
  A1.** The coordinator decides when to start it, so the trigger, the brief and the "open nothing before it replies" rule live in the coordinator
  prompts. The reply format and the read-only rule live in the agent file, which the coordinator never reads. The
  `shared` plugin is a dependency of `component`, `system` and `instance`, so all three prompts reach the agent
  under one name (AC-237.1, AC-237.2). ADR: `docs/adr/<n>-the-coordinator-diagnoses-in-a-subagent.md`. t4 creates it with
  `cplat adr add`. It sits next to ADR-082 and records the kill rule of AC-237.8.
- **The agent is Sonnet with `tools: Read, Grep, Glob, Bash`, without `Edit` or `Write`.** Bash is needed to read
  the CI logs (`gh run view --log-failed`) and `cplat ... --json`. The rule in its prompt is what keeps it from changing anything (AC-237.2). A
  `false alarm` verdict changes nothing about a refused gate. The coordinator prompts say this in the same sentence,
  because a refused gate is overruled only by the person (spec 048).
- **`cplat system release` is a new verb of the `system` noun, `scripts/cplat/sysrelease*.py`.** It mirrors the
  spec 216 driver: a detached `--loop` process, a state file written by the starting call and a progress file written
  only by the driver. It reuses `detached.cplat_cmd`/`refuse_ephemeral`, `appship_proc.alive` and
  `appship_driver.SCRUBBED`, as the note asks. No code is shared with `appship_*` state, because a release has no spec,
  no phases and no plan.
- **The driver runs each component's steps as `cplat component release …`, `git` and `gh` subprocesses with `cwd` set
  to that component's clone.** It does not call `comprelease` functions in-process. Every `gh`/`git` lookup therefore resolves
  the slug from the clone's own remote, so a commit of one component is never looked up in another's repo (AC-237.5,
  AC-237.7). The step's lines in the `STOPPED:` report are the `cplat` lines the person would have seen. The single
  seam `run_cmd(component, cwd, argv)` is what the simulation replaces.
- **Components run in parallel, one thread per component inside the one driver process (A6).** A thread has its own
  clone, and the driver writes the progress file under a `threading.Lock`. One process keeps the single-driver check
  and the liveness check simple.
- **The driver re-runs `target` as its first step and stops the component if the commit or version differs from the
  announced one.** The `release …` line printed at start is then what gets tagged, or nothing is ("nothing tagged but
  the target commit").
- **The follow-up is written by the driver (A9), grouped with `nextbuild.release_sections`.** The next development
  version uses the same per-shape commands the release agents use: Python sets `[project] version` and runs `devbox run -- uv lock`, Java
  runs `devbox run -- mvn -B versions:set`, TypeScript and web run `devbox run -- pnpm version … --no-git-tag-version --no-git-checks`.
  Nothing runs when `version_file` is null. This work happens in a temporary worktree of the clone, so the clone's checkout is never touched.
- **The skip reason of a refused target** is the target's `reason`. `; next: <next>` follows it unless the reason is
  "nothing new since …" or "… is already released as …", where the target's promote hint does not apply. `comprelease` is not changed (non-goal).
- **The journey's "Release the API and the web UI" row maps to `/system:release`** (`docs/USER-JOURNEY.md`), so that a
  coordinator reading the commands finds the one call (AC-237.8). The note about `/platform:next` offering
  `/system:release` stays a follow-up, as the note says.
- **The prompts grow** (one new command, one new agent, five rule sentences). The baseline is raised once, in t4, through
  `cplat platform rules rebaseline` after both benchmarks (AC-237.3, A12). The prompts and the rebaseline are one task,
  because `cplat platform rules check` fails a tree above the baseline.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/sysrelease.py` | CLI (`release`, `release wait`, hidden `--loop`), start: shape check, single-driver check, per-component target, state, `spawn`/`alive` seams, `progress()` reader | new |
| `scripts/cplat/sysrelease_driver.py` | the driver loop: one thread per component, the seven steps, the progress file, the end record | new |
| `scripts/cplat/sysrelease_followup.py` | CHANGELOG entry, next-version edit, worktree, commit, push, PR, `cplat pr wait --merge` | new |
| `scripts/cplat/sysrelease_wait.py` | `release wait`: step lines, one result, report table | new |
| `scripts/cplat/cplat.py` | `NOUNS["system"]["release"] = ("sysrelease", [])`, usage line | changed |
| `scripts/cplat/waitdetach.py` | `("system", "release", "wait")` in `WAIT_COMMANDS` | changed |
| `plugins/shared/agents/diagnose.md` | the diagnosis agent | new |
| `plugins/system/commands/release.md` | `/system:release`: relays start and wait | new |
| `plugins/{component,system,instance}/commands/*.md` (A1) | one diagnosis rule sentence each | changed |

## Contract

### The diagnose agent `shared:diagnose` (AC-237.1, AC-237.2)

Front matter: `name: diagnose`, `model: sonnet`, `tools: Read, Grep, Glob, Bash`, description under 260 characters.

**Brief:** the coordinator sends exactly this, and nothing else from its context:

```
COMMAND: <the cplat command line as run>
REPO: <absolute path of the repo it ran in>
OUTPUT:
<the command's stdout and stderr as printed, with the exit code on the last line: "exit <n>">
```

**Reply:** at most 15 lines, in this order:

```
verdict: real failure | false alarm | environment
fix: <one line: the step to run or the change to make, and where>
evidence: <log path or URL>:<line range> — <what it shows>      # one or more lines
<optional free lines, within the 15>
```

`real failure` means the code or config the command checked is broken. `false alarm` means the check reported a failure that the evidence
contradicts, as in #1242. `environment` means runner, network, cluster, credentials or a GitHub outage.

**The agent's rules** (in its prompt, each with a reason): it reads only, so it never edits, commits, pushes, tags, merges,
reruns a job (`gh run rerun` included) or files an issue. It reads from the brief first, then the logs and files the
output names. It reports at most 15 lines. It reads `cplat` output whole.

### The rule sentence in each prompt of A1 (AC-237.1, AC-237.3)

Prompts: `plugins/component/commands/release.md` (section Rules), `plugins/component/commands/ship.md` (section
`cplat`), `plugins/system/commands/ship.md` (section Rules), `plugins/system/commands/release.md` (its Rules),
`plugins/instance/commands/promote.md` (after the "read whole" line). Each gets one rule. The wording may vary per prompt, but every version holds:

- the triggers `RED:`, `NO RUN:`, `ESCALATED:`, and output or an exit code the prompt does not describe (a traceback, an
  unknown exit code)
- that exactly one `shared:diagnose` agent is started, with only the command line, its output as printed and the repo path
- that no log is opened and no command is run to investigate before it replies
- a reason clause (for example "so that this session's context stops growing with each investigation")
- acting on the `verdict:` under the prompt's existing rules, where a `false alarm` never passes a gate, tag or merge that `cplat`
  refused, because only the person overrules a refused gate.

`TIMEOUT:`, `WAIT:` and a `REFUSED:` that names its next step are not triggers. The prompts already say what follows them,
and the sentence lists only its triggers. In `/component:ship` the verdict's `fix:` line goes into the brief of the fix round
that `references/ship-land-red.md` runs. That reference is not changed.

Register: one entry per changed prompt, `class: experience`, `source: "#1264"`, and `text` quoting the sentence.
`docs/rules/plugins/shared/agents/diagnose.yml` holds the agent's rule sentences. `docs/rules/plugins/system/commands/release.yml` holds the new command's rules.

Tests (structure only, ADR-103): each prompt of A1 contains `shared:diagnose` and the trigger words. The agent file exists
with `model: sonnet` and no `Edit`/`Write` in `tools`. `rulescheck.check(ROOT).ok`. No sentence is pinned.

### `cplat system release [--repo DIR] [--system NAME]` (AC-237.4)

Run in the gitops-app repo. The checks, in order:

| # | Condition | stdout | exit | effect |
|---|---|---|---|---|
| 1 | `shapecmd.route(repo)["shape"] != "gitops-app"` | `cplat system release runs in a gitops-app repo; release this component with /component:release` | 1 | nothing |
| 2 | `state.driver` set and `alive(pid)` | `driver: pid <pid>, log <path>` then `next: cplat system release wait` | 0 | nothing |
| 3 | otherwise | one line per component of `model.load_dir(gitops.find_app(repo, system)).components`, in system.yaml order (below) | | |
| 3a | no `release` line | … then `nothing to release` | 0 | state written without `driver`; progress file removed |
| 3b | at least one `release` line | … then `driver: pid <pid>, log <path>` and `next: cplat system release wait` | 0 | spawned; state written with `driver` |

Checks 2–3 run under an `fcntl` lock on `<git dir>/cplat-system-release.lock`, so two calls start one driver.
A failed spawn (`OSError`) raises `PlatformError("cannot start the release driver: <error>")`, exit 1.

Per-component lines, decided in this order:

| Case | Line |
|---|---|
| `component.external` | `skip <c>: external component, not released here` |
| `component.repo` is empty | `skip <c>: no repo in system.yaml` |
| clone missing and `gh repo clone` fails | `skip <c>: cannot clone <slug>: <last error line>` |
| the clone's `ship.service_slug(clone)` ≠ `component.repo` | `skip <c>: <clone> is <found slug>, not <repo>` |
| `comprelease.target(clone)` refuses (reason "nothing new since …" or "… is already released as …") | `skip <c>: <reason>` |
| `comprelease.target(clone)` refuses (other) | `skip <c>: <reason>; next: <next>` |
| `ok` | `release <c>: <previous or none> -> <version> on <commit (40 hex)>` |

The clone is `promote.component_clone(gitops, component.repo)`, the clone the system ship uses next to the gitops
repo. It is cloned when missing.

**State** `<git dir>/cplat-system-release.json`, written by the start call only:

```json
{"system": "<name>", "started": "<iso>",
 "driver": null | {"pid": 4242, "log": "<path>", "started": "<iso>"},
 "components": [{"name": "api", "repo": "acme/shop-api", "clone": "<abs path>", "commit": "<40 hex>",
                 "version": "v0.4.0", "previous": "v0.3.1" | null, "shape": "service-python",
                 "subjects": ["feat: …"], "version_file": {"file": "pyproject.toml", "next": "0.4.1.dev0"} | null}],
 "skipped": [{"name": "web", "reason": "<the text after 'skip web: '>"}]}
```

The driver log is `headless.log_dir(gitops) / "<YYYY-mm-dd_HHMMSS>-system-release-driver.log"`. `spawn` runs
`[*detached.cplat_cmd(), "system", "release", "--loop", "--repo", <gitops>]` through `detached.refuse_ephemeral`, with
`cwd` set to gitops, `start_new_session=True`, stdin DEVNULL, stdout and stderr appended to the log, and the environment without
`appship_driver.SCRUBBED`. `alive(pid)` is `appship_proc.alive(pid, marker="release")`.

### The release driver (`cplat system release --loop`, AC-237.5)

One thread per entry of `state.components`. Each thread runs these named steps in order and stops the component at the first
stop. Every command goes through `run_cmd(component, cwd, argv) -> Step(code, out, err)`, and `cwd` is the component's
clone or a worktree inside the clone's git dir.

| # | Step name | Commands (cwd = clone) | Go on | Stop line (`stopped.reason`) |
|---|---|---|---|---|
| 1 | `target` | `cplat component release target --json --repo <clone>` | exit 0 and same `commit` and `version` as the state | exit 1: `target refused: <reason>`; changed: `target changed to <version> on <commit>; run cplat system release again` |
| 2 | `gates` | `cplat component release gates --commit <C> --repo <clone>` | exit 0 | exit 1, or exit 2 on the 3rd call: `gates need agents: run /component:release in <clone>` |
| 3 | `wait-commit` | `cplat component release wait --commit <C> --repo <clone>` | exit 0 (`GREEN:`) | exit 1: its first line (`RED: …`, `NO RUN: …`, `NO COMMIT: …`); exit 2 on the 3rd call: `<the TIMEOUT line> (cause environment)` |
| 4 | `tag` | `git tag -a <V> <C> -m "Release <V>"`, then `git push origin <V>` | both exit 0 | `tag failed: <last error line>` |
| 5 | `wait-tag` | `cplat component release wait --tag <V> --repo <clone>` | exit 0 | as step 3 |
| 6 | `follow-up` | see below | PR merged | `follow-up PR <url or "not opened">: <first line of the failed command>` |
| 7 | `issues` | `cplat component release issues --version <V> --previous <P> --repo <clone> --json` (`--previous` left out for a first release) | exit 0 | `issues: <first line>` |

The `ACCEPTED:` line of step 3, if there is one, is kept for the CHANGELOG. The `GREEN:` line of step 5 gives `tag_job`, the text inside its
first parentheses (for example `release-image: success`).

**Follow-up** (`sysrelease_followup.write(component, state_entry, accepted_line) -> (url | None, Step)`):

1. `git fetch -q origin`, then `git worktree add -B release/<V> <clone git dir>/cplat-system-release/<V> origin/main`.
2. Prepend to `CHANGELOG.md`, creating the file when it is missing. Empty sections are left out. The lines are `nextbuild.release_sections(clone, shape, subjects)`:

   ```
   ## [X.Y.Z] — YYYY-MM-DD

   Tagged commit: <C[:7]>

   ### Added
   - <subject>
   ### Fixed
   - <subject>
   ### Changed
   - <subject>
   ### Accepted vulnerabilities
   - <the ACCEPTED: line without its prefix>
   ```
3. The next version. `version_file` null: nothing. `pyproject.toml`: set `version = "<next>"` in `[project]`, then `devbox run -- uv lock`.
   `pom.xml`: `devbox run -- mvn -B versions:set -DnewVersion=<next> -DgenerateBackupPoms=false`.
   `package.json`: `devbox run -- pnpm version <next> --no-git-tag-version --no-git-checks`.
4. `git add -A` and `git commit -s -m "chore(release): <V> changelog and next development version"`. The subject matches
   `comprelease.FOLLOW_UP`, so a later target ignores it.
5. `git push -u origin release/<V>`, then `gh pr create --base main --head release/<V> --title "<the commit subject>" --body
   "<## Release <V> — follow-up, the tagged commit, the entry, the next version>"`.
6. `cplat pr wait <url> --merge -R <component.repo>`, then exit 0 for a merged PR.
7. Always `git worktree remove --force <path>`.

The tag is pushed before step 6 can merge, so no follow-up merges before the tag. A stop at step 6 or 7 leaves the
release tagged, and the report shows it as stopped at that step with the tag.

**Progress file** `<git dir>/cplat-system-release-driver.json`. Only the driver writes it, atomically (`tmp` +
`os.replace`, under a lock):

```json
{"system": "shop", "pid": 4243, "sid": 4242, "log": "<path>", "started": "<iso>",
 "components": {
   "api": {"state": "running" | "released" | "stopped", "clone": "<path>",
           "steps": [{"step": "wait-commit", "cmds": [["cplat", "component", "release", "wait", "--commit", "<C>", "--repo", "<clone>"]],
                      "cwd": "<clone>", "at": "<iso>", "code": 0 | null, "lines": ["<non-empty output lines>"], "ended": "<iso>" | null}],
           "result": {"version": "v0.4.0", "commit": "<40 hex>", "tag_job": "release-image: success",
                      "follow_up": "<url>" | null, "issues": ["#42"]} ,
           "stopped": null | {"step": "wait-commit", "reason": "<stop line>", "lines": ["<the cplat lines of that step>"]}}},
 "end": null | {"kind": "done", "at": "<iso>"}}
```

`progress(gitops)` (in `sysrelease.py`) reads it. A file whose `pid` or `sid` is not `state.driver.pid` is ignored, as in
`appship_driver.written_by`. Each command is logged as `=== HH:MM:SS <component> <step>: <argv>`, then its output,
then `=== exit <code>`. Once all threads have ended, the driver writes `end: {"kind": "done"}`, stopped components included, and exits 0.

### `cplat system release wait [--repo DIR] [--timeout T]` (AC-237.6)

Default `T = 540`. It polls every 5 s (`waits.now`/`waits.sleep`) against a fixed deadline and ends by `T + 10` s. It
runs in `waits.running("cplat system release wait", gitops)`. For each step that ended during the call it prints
`HH:MM:SS <component>: <step> -> exit <code>`. The first match of each poll is the single result:

| # | Condition | Exit | Output |
|---|---|---|---|
| 0 | no state, or a state without `driver` | 1 | `no release driver recorded here; start one with cplat system release` (at once) |
| 1 | end `done`, no component `stopped` | 0 | `DONE: system <system> released <n> component(s), skipped <k>`, the table, `log: <path>` |
| 2 | end `done`, a component `stopped` | 1 | `STOPPED: system <system>: <s> of <n> component(s) stopped`, the table, then per stopped component `<c> stopped at <step>: <reason>` and its `lines` indented two spaces, then `log: <path>` |
| 3 | no end and `alive(pid)` is false | 1 | as row 2, where each `running` component counts as stopped at its last step with reason `the release driver ended without a result` |
| 4 | deadline, a step started or ended during the call | 0 | `WAIT: release driver still going, progress in the last <T>s; run the same wait again` |
| 5 | deadline, nothing changed | 2 | `TIMEOUT: system release <system>: <c> at <step>[, <c> at <step>…]; no driver step for <waits.duration(...)>; log <path>` |

The table (rows in state order, released and stopped first, then skipped):

```
| Component | Version | Tagged commit | Tag image job | Follow-up PR | Issues closed |
|---|---|---|---|---|---|
| api | v0.4.0 | <C[:7]> | release-image: success | <url> | #42, #7 |
| worker | v1.2.0 | <C[:7]> | - | - | - |                      # stopped after the tag: values it reached, "-" for the rest
| web | skipped | - | - | - | nothing new since v0.2.0 |
```

A stopped component that reached no tag shows `stopped at <step>` in the Version column.
Under `cplat headless` the wait detaches like the other waits (`waitdetach.WAIT_COMMANDS`).

### `/system:release` (AC-237.4, AC-237.6, A5, A10)

`plugins/system/commands/release.md`. The description stays under 260 characters, with the usage `/system:release`. Body: run it in the gitops-app
repo. Run `cplat system release` once and print it verbatim, with no confirmation (A10). On exit 1 or `nothing to release`, stop. On `driver:`, run
`cplat system release wait` and act on the result. `WAIT:` and `TIMEOUT:` mean wait again; after three `TIMEOUT:` in a row, report an environment
problem (cause `environment`). `DONE:` and `STOPPED:` mean print the result. For a `gates need agents` line, offer `/component:release` in that repo.
A `STOPPED:` with `RED:`, `NO RUN:` or other unexplained lines goes to the diagnosis rule. The session never runs
`cplat component release …` itself, because the driver runs those steps in each clone and a second actor would race it. It ends with the hand-over
`cplat next --json`, reads `cplat` output whole and keeps the issue-consent hard rule.

## Data

There is no persisted data beyond the two files under the gitops repo's git dir. Both are never committed. A new start
replaces the state and removes the old progress file.
