---
spec_id: 237-the-coordinator-diagnoses-in-a-subagent
shape: platform
spec_hash: 747960414921
summary: "A failed `cplat` step is diagnosed by one read-only Sonnet agent (`shared:diagnose`) named in the five coordinator prompts; `cplat system release` releases every component with unreleased changes through a detached driver, in each component's own clone, and `cplat system release wait` reports once; `/system:release` relays both"
tasks:
  - id: t1
    title: "`cplat system release`: shape check, per-component target lines, state, one detached driver"
    files: [scripts/cplat/sysrelease.py, scripts/cplat/cplat.py]
    covers: [AC-237.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "The release driver: the seven steps per component in its own clone, in parallel, and the follow-up PR"
    files: [scripts/cplat/sysrelease_driver.py, scripts/cplat/sysrelease_followup.py]
    covers: [AC-237.5, AC-237.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: "`cplat system release wait`: step lines and one result (DONE, STOPPED, WAIT, TIMEOUT) with the report table"
    files: [scripts/cplat/sysrelease_wait.py, scripts/cplat/waitdetach.py]
    covers: [AC-237.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "Diagnosis agent, the rule in the five coordinator prompts, `/system:release`, register, ADR, docs, versions and the rebaseline"
    files: [plugins/shared/agents/diagnose.md, plugins/system/commands/release.md, plugins/component/commands/release.md, plugins/component/commands/ship.md, plugins/system/commands/ship.md, plugins/instance/commands/promote.md, docs/rules/plugins/shared/agents/diagnose.yml, docs/rules/plugins/system/commands/release.yml, docs/rules/plugins/component/commands/release.yml, docs/rules/plugins/component/commands/ship.yml, docs/rules/plugins/system/commands/ship.yml, docs/rules/plugins/instance/commands/promote.yml, docs/rules/register.yml, docs/adr/README.md, docs/AGENTS.md, docs/USER-JOURNEY.md, plugins/shared/README.md, plugins/system/README.md, plugins/shared/.claude-plugin/plugin.json, plugins/component/.claude-plugin/plugin.json, plugins/system/.claude-plugin/plugin.json, plugins/instance/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/changelog.d/237-system-release-and-diagnosis.added.md]
    covers: [AC-237.1, AC-237.2, AC-237.3, AC-237.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
---

# Plan — 237 The coordinator diagnoses in a subagent and releases a system in one call

The contract is [design.md](design.md). Level 1 is t1: the verb, the start, the state file and the `progress()` reader
that t2 and t3 build on. It also adds the `NOUNS` entry that `cplat platform rules check` needs to resolve
`cplat system release` in t4's prompt. Level 2 runs t2 (driver), t3 (wait) and t4 (prompts and docs) at once, and they
share no file. t3 tests its results against progress files it writes itself in the design's format, so it does not
wait for t2. The prompts and the baseline raise stay in one task (t4), because the rules check fails a tree whose prompts
pass the baseline.

## t1 — `cplat system release`: shape check, per-component target lines, state, one detached driver

**Files:** scripts/cplat/sysrelease.py, scripts/cplat/cplat.py
**Covers:** AC-237.4
**Goal:** Run in a gitops-app repo, `cplat system release` prints one `release`/`skip` line per component. It then starts one
detached release driver, or it prints `nothing to release` and starts nothing. In another shape it refuses, naming
`/component:release`. With a live driver it prints the existing `driver:` line. All of this follows design.md, "`cplat system release`".

**Implementation notes:**
- `sysrelease.py` (module docstring in the style of `appship_driver.py`'s): `STATE_FILE = "cplat-system-release.json"`,
  `PROGRESS_FILE = "cplat-system-release-driver.json"`, `LOCK_FILE = "cplat-system-release.lock"`. Paths go under
  `core.git_dir(repo)`.
- The seams that tests replace are `spawn(gitops) -> dict` (argv, env and log as design.md lists), `alive(pid)` (→
  `appship_proc.alive(pid, marker="release")`), `clone_of(gitops, slug)` (→ `promote.component_clone`) and `target(clone)` (→
  `comprelease.target`).
- `start(gitops, system) -> (code, lines)`: the condition table in order, under an `fcntl` lock. Components come from
  `model.load_dir(gitops.find_app(repo, system))`, and each line case follows the design's per-component table. The state written holds
  `components` (with `subjects` and `version_file` from the target) and `skipped`. A new start removes the old progress
  file.
- `progress(gitops, st=None) -> dict | None` reads the progress file and ignores one whose `pid`/`sid` is not
  `state.driver.pid` (as `appship_driver.written_by`). `load_state(gitops)` is public too. t2 and t3 import both.
- `main(argv)` is argparse with an optional positional `wait`, `--repo` (default `.`), `--system`, `--timeout` (default 540),
  a hidden `--interval` (5.0) and a hidden `--loop`. `--loop` calls `sysrelease_driver.loop(gitops)` and `wait` calls
  `sysrelease_wait.main_wait(gitops, timeout, interval)`. Both are imported lazily, because t2 and t3 add the modules.
- `cplat.py`: `"release": ("sysrelease", [])` under `NOUNS["system"]`, plus a usage line
  `cplat system release [wait] [--timeout T]` in the module docstring.

**Done when:** the AC-237.4 acceptance tests pass. `cplat system release` in a fake gitops repo with two component clones
prints the lines of the table, writes the state and calls `spawn` once. A second call with `alive` true reprints the driver.

## t2 — The release driver: the seven steps per component in its own clone, in parallel, and the follow-up PR

**Files:** scripts/cplat/sysrelease_driver.py, scripts/cplat/sysrelease_followup.py
**Covers:** AC-237.5, AC-237.7
**Goal:** `cplat system release --loop` releases every component of the state at once, one thread each. Each thread runs
`target`, `gates`, `wait-commit`, `tag`, `wait-tag`, `follow-up` and `issues` in that component's clone, with the go-on and
stop rules of design.md, "The release driver". It records every step in the progress file and ends with `end: done`.

**Implementation notes:**
- `sysrelease_driver.py`: dataclass `Step(code, out, err)` and the seam `run_cmd(component, cwd, argv) -> Step`
  (`subprocess.run`, captured, env without `appship_driver.SCRUBBED`). cplat commands use `detached.cplat_cmd()` as the
  prefix, and the recorded `cmds` keep the logical `["cplat", ...]` form.
- `loop(gitops) -> int`: load the state with `sysrelease.load_state`, write the initial progress file (`pid`, `sid` =
  `os.getsid(0)`, every component `running`), start one `threading.Thread` per component and join them all, then write
  `end`. Progress writes go through one `threading.Lock`, `tmp` + `os.replace`.
- `release_one(name)` runs the step table. A `cwd` that is neither the component's clone nor a path under the clone's git dir
  raises (a guard that AC-237.7 checks). Steps 3 and 5 retry exit 2 up to 3 calls, and step 2 does the same. On a stop it sets `stopped`
  `{step, reason, lines}` and `state: stopped`, otherwise `result` and `state: released`.
- Step 1 compares `commit` and `version` with the state entry. Step 4 runs `git tag -a` then `git push origin <V>`. Step 7
  leaves out `--previous` for a first release and reads `issues` from its JSON.
- `sysrelease_followup.write(run_cmd, component, entry, accepted) -> (url | None, Step)`: the steps 1–7 of design.md,
  "Follow-up". `changelog_entry(version, commit, sections, accepted, today) -> str` is a pure function over
  `nextbuild.release_sections`. `set_next_version(worktree, version_file)` edits `pyproject.toml` `[project] version`
  and leaves the `devbox run --` commands of the other shapes to `run_cmd`.
- The worktree is removed in a `finally`.

**Done when:** the AC-237.5 and AC-237.7 acceptance tests pass. Every simulated scenario of AC-237.7 takes exactly the steps of
AC-237.5 in order, with each `cwd` inside its own component's clone. The suite stays under 60 seconds.

## t3 — `cplat system release wait`: step lines and one result (DONE, STOPPED, WAIT, TIMEOUT) with the report table

**Files:** scripts/cplat/sysrelease_wait.py, scripts/cplat/waitdetach.py
**Covers:** AC-237.6
**Goal:** `cplat system release wait [--timeout T]` prints one line per step that ended during the call and ends by T + 10 s with
exactly one of the results in design.md, "`cplat system release wait`", including the report table.

**Implementation notes:**
- `sysrelease_wait.py`: `wait(gitops, timeout, interval=5.0) -> (code, lines)`, polling with `waits.now`/`waits.sleep`
  against a fixed deadline. `main_wait(gitops, timeout, interval) -> int` wraps it in
  `waits.running("cplat system release wait", gitops)` and prints. It reads the state with `sysrelease.load_state` and
  the progress file with `sysrelease.progress`, and checks liveness through `sysrelease.alive`.
- The rows are checked in the order of the table: no driver, done without stops, done with stops, driver dead without end,
  deadline with progress, deadline without.
- `report_table(state, progress) -> list[str]`: released and stopped components in state order, then `skipped` from the
  state. Stopped blocks follow, with the step's `lines` indented two spaces.
- Step lines are `HH:MM:SS <component>: <step> -> exit <code>`, printed once per step (by component and index).
- The TIMEOUT line names each `running` component with its last step and the time since the newest `ended`/`at`
  (`waits.duration`).
- `waitdetach.py`: add `("system", "release", "wait")` to `WAIT_COMMANDS`.

**Done when:** the AC-237.6 acceptance tests pass. Each result row is produced from a written progress file and state.
`TIMEOUT:` exits 2 within T + 10 s on a fake clock. With no state, the wait exits 1 at once.

## t4 — Diagnosis agent, the rule in the five coordinator prompts, `/system:release`, register, ADR, docs, versions and the rebaseline

**Files:** plugins/shared/agents/diagnose.md, plugins/system/commands/release.md, plugins/component/commands/release.md,
plugins/component/commands/ship.md, plugins/system/commands/ship.md, plugins/instance/commands/promote.md,
docs/rules/plugins/shared/agents/diagnose.yml, docs/rules/plugins/system/commands/release.yml,
docs/rules/plugins/component/commands/release.yml, docs/rules/plugins/component/commands/ship.yml,
docs/rules/plugins/system/commands/ship.yml, docs/rules/plugins/instance/commands/promote.yml, docs/rules/register.yml,
docs/adr/README.md, docs/AGENTS.md, docs/USER-JOURNEY.md, plugins/shared/README.md, plugins/system/README.md,
plugins/shared/.claude-plugin/plugin.json, plugins/component/.claude-plugin/plugin.json,
plugins/system/.claude-plugin/plugin.json, plugins/instance/.claude-plugin/plugin.json, .claude-plugin/marketplace.json,
docs/changelog.d/237-system-release-and-diagnosis.added.md
**Covers:** AC-237.1, AC-237.2, AC-237.3, AC-237.8
**Goal:** Add the `shared:diagnose` agent and the diagnosis rule in each prompt of A1. Add the new `/system:release` command,
with register entries for every new or changed rule sentence. Write the ADR with the kill rule of the measure, the docs and the
version bumps. Raise the prompt-size baseline through `cplat platform rules rebaseline` after both benchmarks.

**Implementation notes:**
- `plugins/shared/agents/diagnose.md`: the front matter, brief, reply and rules of design.md, "The diagnose agent". Use the
  standard header line (Hard rule / practice), the "read `cplat`'s output whole" line and the 15-line report line.
- The rule sentence of design.md, "The rule sentence in each prompt of A1", goes into `component/commands/release.md`
  (Rules), `component/commands/ship.md` (`## cplat`), `system/commands/ship.md` (Rules), `instance/commands/promote.md`
  (after the read-whole line) and the new `system/commands/release.md`. Each gets a register entry: `class: experience`,
  `source: "#1264"`, quoting the prompt's text. `system/commands/ship.md` must stay below the 7452 bytes that
  `test_216_prompts` pins.
- `plugins/system/commands/release.md` as design.md, "`/system:release`". Register every rule sentence in
  `docs/rules/plugins/system/commands/release.yml`. The issue-consent sentence is `class: hard`,
  `hard: issue-filing-needs-consent`.
- ADR: `cplat adr add the-coordinator-diagnoses-in-a-subagent --decision "A coordinator hands a failed cplat step to one
  read-only Sonnet diagnose agent and acts on its verdict"`, then fill in Context (journey 36: 24.6 of 43.2 M tokens, the
  release step's 149 calls, #1242, #1264), Decision, and Consequences with the kill rule: the first journey measured with
  journey 36's sentences (`cplat platform runs journey measure`) must show the coordinator sessions at ≤ 18.4 M tokens,
  or the diagnosis rule is retired through the register in the next release. Reference ADR-082. `cplat adr add` also
  updates `docs/adr/README.md`, and it assigns the ADR's number, so the ADR file is not in `files`.
- Docs: in `docs/AGENTS.md`, a `diagnose` row with `sonnet` in the `shared` plugin table (`test_spec_agents` matches the table against
  the files) and `cplat system release` beside the system ship waits. In `docs/USER-JOURNEY.md`, the "Release the API and the web UI" row and the
  commands block use `/system:release` in the gitops repo. `plugins/shared/README.md` gets the agent and
  `plugins/system/README.md` the command.
- Versions: minor bumps for `shared` and `system` (a new agent or command), patch bumps for `component` and `instance`, each in
  `plugin.json` and `.claude-plugin/marketplace.json`. Changelog fragment
  `docs/changelog.d/237-system-release-and-diagnosis.added.md` names `/system:release`, `cplat system release`, the
  diagnose agent and the measure with its kill rule.
- Last: commit, run `cplat platform runs benchmark quick-task --plugins plugins --reset-first` and the same for
  `build`, then `cplat platform rules rebaseline --reason "diagnose agent and /system:release (spec 237)"`. Commit
  `docs/rules/register.yml`. Then `cplat platform rules check` and `cplat platform pr-check` pass.

**Done when:** the AC-237.1, AC-237.2, AC-237.3 and AC-237.8 acceptance tests pass, and `cplat platform rules check`
passes. The AC-237.8 tests cover what can be checked now: the ADR's kill rule and the changelog fragment. The token measure itself is read on the
first journey after the release.
