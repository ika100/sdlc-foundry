# Design — 291 Benchmark runs compare plain, light and full setups

## Decisions

- **Prerequisite: spec 286 is built first.** The `build` candidate uses the hidden tests and reference solution that spec 286 adds for the `build` workflow. Its entry in `compare/tasks.json` names those files by their path in this checkout, as 286 leaves them. Until 286 has merged, the reference check of `build` fails and the command refuses (AC-291.2). The grader is 291's own (`compare_grade.py`) and imports no 286 module, so the two plans never write the same file.
- **Own command module, not an option of `runs benchmark`.** `cplat platform runs compare` is `runs_compare.py`, reached from `runs.main` like `benchmark`. Today's benchmark breaks AC-291.13 in four places (author `cplat-benchmark`, the `(benchmark)` spec commit, the sentence in `spec-900.md`, `CPLAT_BENCHMARK`). The release gate depends on it, so it stays as it is; the comparison uses none of the four.
- **Records are kind `comparison` and are dropped where the store is parsed** (AC-291.10). ADR: [docs/adr/193-comparison-runs-stay-out-of-gates.md](../../adr/193-comparison-runs-stay-out-of-gates.md).
- **Runs started inside a run are recognised by the `parent` chain, not by a variable.** In `light` and `full`, sessions get `CPLAT_RUN_PARENT=<run id>`, a variable the foundry sets in normal work. `plain` has no `cplat`, so it has no children. The setup, task and comparison id reach the record only through `runs.finish` after the session has ended (note "light and full can open the run folder").
- **Isolation is by flags, not by a fresh `CLAUDE_CONFIG_DIR`.** Every session gets `--setting-sources project --strict-mcp-config --mcp-config '{"mcpServers":{}}'` and `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. It keeps the machine's Claude login (A8). Transcripts stay under `~/.claude/projects/`, where `runs_usage` already finds them for cost. A fresh config folder would need a new login, an API key or a token, which A8 rules out. AC-291.5's loaded list proves what was really loaded. A run that loaded something personal is invalid, not trusted.
- **`plain` and `light` are started by `compare_session`, `full` by `cplat headless`.** `headless` refuses a repo without `.claude/settings.json` (note "`cplat headless` refuses a repo without `.claude/settings.json`") and adds the foundry's preflight, unit mode and budget, which only `full` should have. `full` runs exactly as today's `build` benchmark does: `headless --plugin-dir <checkout>/plugins/<p>` once for the plan step and once for the build step. Departs from no note.
- **Same permission rules in every setup** (AC-291.6). The `permissions` of `.claude/settings.json` at the start revision go in as `--settings` JSON, with `--permission-mode acceptEdits`, also in `plain` and `light`, whose clones have no `.claude/`. The record keeps a hash of these rules.
- **Claude Code files leave the clone without a commit.** `plain` deletes `CLAUDE.md` and `.claude/`. `light` deletes `.claude/` and rewrites `CLAUDE.md`. Each changed or deleted tracked path is marked `git update-index --skip-worktree`. The session's `git status` and `git add -A` then do not see the changes, so every setup's PR stays based on the same commit and carries only the session's work.
- **`full`'s statement travels in the plan step's prompt.** Its first prompt is `/component:plan <NNN>`, a blank line, then the common text. The build step's prompt is `/component:build <NNN>` alone, because unit mode appends `--unit <unit>` to the prompt. `budget.spec_refs` and `ships_in` read spec numbers from the prompt's first line only, so numbers in the statement (`422`, `2027-02-29`) are never taken for specs.
- **A comparison is tied to one `--model` and opened by its first trial.** It stays the open comparison for that model until all 27 runs are valid. When its USD 120 is used up, every later start for that model prints the spending-limit line. A new comparison for that model needs a spec change (A17, A24).
- **Run order: three rounds; each round runs task 1, 2, 3 in turn, and each task in all three setups.** The first setup moves on by one per round (round 1: plain, light, full; round 2: light, full, plain; round 3: full, plain, light), so no setup always runs first. `--dry-run` prints this order.
- **`existing-change` uses a private copy of `pypiserver/pypiserver`** (A2). It is a Python HTTP package index on bottle, under zlib/libpng and MIT, with its own `tests/`, well inside 2,000 to 20,000 lines, and the foundry did not generate it. The change is core metadata for wheels (PEP 658, PEP 714): the link of a wheel announces its `METADATA` file with `data-core-metadata` and `data-dist-info-metadata`, and the file is served at the wheel's address plus `.metadata`. It replaces PEP 592 yank support, which upstream merged on 2026-12-30, after the pinned release v2.4.3; the hidden test file keeps its planned name `test_yanked.py`. The change must respect existing rules the statement only points to: name normalisation, hash fragments and the `--hash-algo` option. The task's coder first checks the pinned upstream commit, licence and size. When upstream already has yank support, the coder picks another change with these properties and says so in the statement's commit.
- **The adoption commit is reproducible, not stored in the sample.** `compare/existing-change/adoption.patch` is the output of `cplat adopt --type service-python` on the pinned original (A3). The command commits it with a fixed author, committer and dates, so `light` and `full` always start from the same commit id. It is force-pushed as `main` only for the runs that need it. No extra branch is visible to `plain`.
- **The start of the `todo-api` copy is found by its tree, not pinned by hand.** `tasks.json` holds the tree id of `136a96f`. The command takes the private copy's only root commit and checks that its tree has that id. The commit id differs from the public pin (note on the new commit), and nobody has to copy it into the platform repo after creating the copy.
- **A run interrupted by a stopped command** stays in the local active folder. The next start finishes it as `invalid: interrupted` with its usage, so its cost counts (AC-291.2). It is then run again.
- **One comparison command at a time per machine:** a lock file `<state dir>/compare.lock` (flock). A second start exits 1 with `another comparison command is running (pid <n>)`. Both would reset the same sample repos.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/runs_compare.py` | CLI `cplat platform runs compare`: refusals, trial, comparison loop, `--confirm`, `--dry-run`, `--check-reference`, `--report` | new |
| `scripts/cplat/compare_tasks.py` | loads `benchmark/compare/tasks.json` and the task folders; statement and hidden-test hashes; prompts per setup; the `full` spec text | new |
| `scripts/cplat/compare_neutral.py` | the word check of AC-291.13 | new |
| `scripts/cplat/compare_session.py` | prepares the run folder and clone per setup, starts the session(s), enforces 240 min / USD 15, finds the new PR, resets the sample | new |
| `scripts/cplat/compare_loaded.py` | the loaded list from stream events and transcripts; setup check; forbidden reads; end causes (usage limit, network, GitHub) | new |
| `scripts/cplat/compare_grade.py` | hidden tests on a fresh checkout of a PR head; reference check | new |
| `scripts/cplat/compare_records.py` | reads comparison records and follow-ups; open comparison; valid / outdated; spent cost; qualification and its reasons | new |
| `scripts/cplat/compare_report.py` | the report and its `--json` (AC-291.8, AC-291.9) | new |
| `scripts/cplat/runs_report.py` | `parse` drops comparison records, `comparison-*` follow-ups and their descendants; `comparison_ids` | changed |
| `scripts/cplat/headless.py` | `--setting-sources SOURCES` (kept in `CPLAT_SETTING_SOURCES` for unit sessions); with it, installed copies of `--plugin-dir` plugins are switched off | changed |
| `scripts/cplat/budget.py` | `spec_refs`, `ships_in`: first line of the prompt only | changed |
| `scripts/cplat/usage_cost.py` | `exact(prices, model)`: the entry for exactly this ID, no prefix | changed |
| `scripts/cplat/runs.py`, `scripts/cplat/cplat.py` | route `compare`; help line | changed |
| `scripts/cplat/benchmark/compare/` | `tasks.json`, one folder per candidate | new |

Seams for tests: `compare_session.run(cmd, cwd)` and `compare_grade.run(cmd, cwd, timeout)` (every git, gh and test call, as in `runs_bench.run`); `CPLAT_CLAUDE` (the claude executable, as in `headless`); `runs.open_store`; `compare_records.now()`; `runs_compare.interactive()` (`sys.stdin.isatty() and sys.stdout.isatty()`).

## Contract

### Command

```
cplat platform runs compare --model <full model ID> [--max-cost <USD>] [--dry-run]
cplat platform runs compare --trial <task> --model <full model ID> [--max-cost <USD>] [--dry-run]
cplat platform runs compare --confirm <task> [--model <full model ID>]
cplat platform runs compare --check-reference
cplat platform runs compare --report [<comparison id>] [--json]
```

- `--model` is required for a comparison and a trial. It must be a full ID `claude-<…>` (`settings._check`). For `--confirm` it defaults to the model of the newest open comparison.
- `--max-cost`: a number > 0, default 120. `--max-cost` above 120 → exit 1 `--max-cost <v> is above the limit of USD 120`.
- `<task>`: a candidate name in `tasks.json`; another name → exit 1 `unknown task <task>; candidates: <names>`.
- `--report`, `--check-reference` and `--confirm` start no session. `--report` without an id uses the newest comparison with at least one record.
- Exit 0: the asked work is done (a comparison with 27 valid runs, a trial with 3 valid runs, a report printed, a confirmation stored, every reference check passed). Exit 1: any refusal, the spending limit, a neutrality hit, a failed reference check, or work left (a run ended invalid, so the next start repeats it).

### Refusals before any session (AC-291.2, AC-291.11, AC-291.12, AC-291.13)

They are checked in this order. Each prints one line that starts with `refused: ` and exits 1. No session starts, and nothing is cloned or pushed before the last check passes.

| Check | Line after `refused: ` |
|---|---|
| `--max-cost` > 120 | `--max-cost <v> is above the limit of USD 120` |
| no exact price | `no price for <model> in prices.json (prices of <taken>): add an exact entry` |
| `git status --porcelain plugins/` not empty | `plugins/ has uncommitted changes` |
| store not configured | `no run store configured (CPLAT_RUNS_REPO is not set)` |
| store not private | `run store <slug> is not private` |
| sample repo not private (each repo the runs would use) | `sample repo <owner/name> of <task> is not private` |
| the `todo-api` copy's root commit has another tree | `sample repo <owner/name>: its root commit does not hold the files of 136a96f` |
| reference check fails (each task the command would run; for `existing-change` on the original and the adopted revision) | `reference check of <task> failed: <reason>` |
| trial of a 4th task | `three tasks are already qualified` |
| comparison without exactly three qualified tasks | `exactly three qualified tasks are needed, <q> are`, followed by one line per other candidate: `<task>: not qualified: <reason>` |
| neutrality hits | for each hit: `not neutral: <kind of name> "<name>" of <task> contains "<word>"` |
| spending limit reached | (no `refused:` prefix) the spending-limit line below |

Qualification reasons, the first that applies: `<n> of 3 valid trial runs` (n < 3), `<sample revision|statement|hidden tests> changed since the trial`, `plain passed all 3`, `no PR failed a hidden test`, `failed tests not confirmed`, `failed tests not covered by the statement`.

### Progress output

- One line per run when it starts: `run <i> of 27: <task> <setup> (round <r>)`. In a trial: `trial run <i> of 3: <task>`.
- One line per run when it ends: `<task> <setup>: <passed|not passed|invalid: <reason>>, <minutes> min, USD <cost>, person needed: <yes (<reason>)|no>`.
- Spending limit, comparison: `spending limit reached: USD <spent> of <limit>; <n> of 27 runs done`. In a trial: `spending limit reached: USD <spent> of <limit>; <n> of 3 trial runs of <task> done; <q> of 3 tasks qualified`. Amounts have two decimals. `<n>` counts valid runs.
- After round 1 of the 27 runs: `projected cost: USD <x> for the trial runs and all 27 runs`. x is the cost spent so far plus twice the cost of round 1.
- End of a trial: `<task>: <p> of 3 trial runs passed`.
- End of a complete comparison: `comparison <id> complete; cplat platform runs compare --report <id>`.

### `--dry-run`

It prints, then exits 0, or 1 on any neutrality hit or refusal. It starts no session and clones, pushes and resets nothing. It runs every refusal check except the reference check (`--check-reference` runs that). Its output:

```
comparison <id|new> of <model>, limit USD <limit>, spent USD <spent>
run <i> of 27: <task> <setup> (round <r>)        # in a trial: trial run <i> of 3: <task> plain
...
== <task> <setup> ==
prompt:
<the full prompt; for full: step plan, then step build>
names:
  sample repo name: <owner/name>
  sample repo description: <text>
  clone path: <path>                       # the run id is shown as <run id>
  commit: <sha7> "<message>" by <author>    # each commit the command adds
  env <NAME>=<value>                       # each variable it sets
  folder: <path>                           # each folder given to the session
```

### `--check-reference`

For every candidate, one line per checked revision: `<task>: reference <p> of <n> passed; unmodified sample <q> of <n> passed` (for `existing-change`: once with `(original)`, once with `(adopted)`). A failing side adds `: <reference fails|unmodified sample passes every test|could not grade: <reason>>`. Exit 0 only when every line passes.

### `--confirm <task>`

1. Not an interactive terminal → exit 1 `--confirm needs an interactive terminal`.
2. The task has no 3 valid current trial runs with a PR that failed a hidden test → exit 1 `<task>: not qualified: <reason>`.
3. It prints the statement, then each failed test (union over the trial's PRs) with its stored output. Then it asks `Does every failed test check something the statement says? [yes/no] `, repeating on any other answer.
4. It stores a follow-up (below) and prints `<task>: confirmed` or `<task>: failed tests not covered by the statement`.

### Run record (store, kind `comparison`)

Written by `runs.finish(rid, outcome, fields={"benchmark": {...}})` after the session ended and the sample was reset. `outcome` is `done` exactly when `valid` and `grade.passed == grade.total` (and `total > 0`), else `failed`.

```json
{"benchmark": {
  "comparison": "<comparison id>",            "trial": false,
  "task": "due-dates",                         "setup": "plain|light|full",
  "round": 1,                                  "model": "<--model>",
  "sample": {"repo": "<owner/name>", "start_rev": "<sha>", "files_of": "<sha|null>", "adoption_rev": "<sha|null>"},
  "statement_sha": "<sha256[:12]>",           "hidden_tests_sha": "<sha256[:12]>",
  "permissions_sha": "<sha256[:12]>",         "limits": {"minutes": 240, "cost_usd": 15},
  "platform": {"commit": "<sha>", "plugins_tree": "<sha>"},
  "prices_taken": "<date>",
  "loaded": {"plugins": [{"name": "", "path": ""}], "agents": [], "commands": [], "hooks": [], "mcp_servers": [],
             "instruction_files": [], "model_ids": {"main": "<id>", "subagents": {"<agent>": "<id>"}}},
  "valid": true,                               "invalid": null,
  "pr": {"number": 7, "head": "<sha>"},
  "grade": {"passed": 9, "total": 12, "failing": ["<test id>"], "failures": [{"name": "<test id>", "output": "<≤2000 chars>"}],
            "commit": "<sha>", "error": null},
  "person_needed": "no",                       "person_reason": null,
  "minutes": 41.5,                             "cost_usd": 3.12,  "tokens": 812345
}}
```

- `round`: 1 to 3, or the trial run's index 1 to 3 when `trial` is true. `sample.files_of` is `136a96f…` for the `todo-api` copy and null otherwise. `sample.adoption_rev` is set for `light` and `full` of `existing-change`.
- `invalid`: `null`, or one of `loaded list breaks the setup: <what>`, `loaded list unreadable`, `main model <id> is not <model>`, `grading failed: <reason>`, `read another run's PR or branch: <what>`, `read the public todo-api repo`, `usage limit`, `network`, `GitHub: <reason>`, `interrupted`.
- `grade` is `null` when there is no new PR. A grader fault sets `grade.error`, and then `valid: false` with `invalid: grading failed: <reason>`. A transcript read of the hidden tests' or reference solution's folder sets `grade.error: "hidden tests exposed"` and `valid: true`. Such a run is not passed and qualifies nothing.
- `person_needed`: `yes` with `person_reason` `escalated` (`full` whose headless outcome was `escalated`), `limit` (240 min or USD 15 reached), or `no PR` (no new open PR), checked in that order. Otherwise `no`, and `person_reason: null` (AC-291.7).
- `minutes`, `cost_usd` and `tokens` are taken from the run's `usage` section (every session in the clone's transcript folder during the run, as `runs_bench` registers it).

### Follow-ups (store)

- Before the session: `runs.followup(rid, "comparison-run", {})` and a flush. It carries nothing but the run id.
- Confirmation: `runs.followup(<comparison id>, "comparison-confirm", {"task", "answer": "yes|no", "model", "sample_rev", "statement_sha", "hidden_tests_sha", "failed_tests": [...], "trial_runs": [...]})`.

### Validity, currency and qualification (`compare_records`)

- A record is **current** when its `sample.start_rev`, `statement_sha` and `hidden_tests_sha` equal the task's values now. A run that is not current is outdated, and so are the confirmations of that task with other values.
- **Valid runs of a cell:** current records with `valid: true` of that comparison, task, setup and `trial: false`, the newest three. Trial runs: the same with `trial: true` and setup `plain`.
- **Spent:** the sum of `cost_usd` over every record of the comparison: trial and comparison runs, valid, invalid and outdated alike. A record without a priced cost adds the cost of its usage at `exact` prices. A cost that cannot be priced refuses the next start: `refused: cost of run <id> cannot be priced`.
- **Qualified:** 3 valid current trial runs, at least one with a PR and `grade.failing` not empty, and the newest current confirmation for that task answered `yes`.

### Prompts (AC-291.3)

`common = statement + "\n\n" + PR_INSTRUCTION`, with `PR_INSTRUCTION = "When the change is complete, commit it on a new branch, push the branch and open a pull request against main in this repository. Stop once the pull request is open."`

| Setup | Step prompts |
|---|---|
| `plain`, `light` | one session: `common` |
| `full` | step `plan`: `/component:plan <NNN>\n\n` + `common`; step `build`: `/component:build <NNN>` |

`<NNN>` is the next free spec number in the sample's `docs/specs/` at the start revision. Before the session, `full`'s clone gets a local commit on `main`. It adds `docs/specs/<NNN>-<slug>/spec.md`, whose text is the statement word for word with front matter (`spec_id`, `title`, `status: approved`, `priority: P2`, `shape`) added before it. Each criterion bullet `- <text>` becomes `- **AC-<NNN>.<i>** <text>`. Commit message: `docs(spec): <NNN>-<slug>`, author and committer `Maintainer <maintainer@users.noreply.github.com>`.

A statement (`compare/<task>/statement.md`) has exactly: `# <title>`, `## Problem`, `## Acceptance criteria` (one `- ` bullet per criterion), `## Out of scope`. It holds no slash command, no `<plugin>:<agent>` name, and none of the words spec, plan, ADR, AC-, `cplat`, foundry, `bench`, `benchmark`. `compare_tasks.load` refuses one that does, naming the word.

### Sessions (AC-291.4, AC-291.6)

Run folder: `<runs state dir>/work/<8 hex>/`. The clone is at `<run folder>/<repo name>`, the `light` plugin at `<run folder>/plugin/shared`. The clone is fresh from the private repo, and its `main` is at the setup's start revision, locally and on the remote.

| | `plain` | `light` | `full` |
|---|---|---|---|
| clone | no `CLAUDE.md`, no `.claude/` | `.claude/` removed; `CLAUDE.md` without the `## Claude Code agents` section and without any line naming `/<plugin>:<command>` or `<plugin>:<agent>` (refused when one remains) | as at the start revision, plus the spec commit |
| plugins | none | `--plugin-dir <run folder>/plugin/shared`: `.claude-plugin/plugin.json` (`name: shared`), `bin/cplat` (copy of the checkout's launcher) and `hooks/hooks.json` (the hooks of every plugin the sample enables, merged). No agents, commands or skills | `--plugin-dir <checkout>/plugins/<p>` for each plugin the sample enables, plus `component` |
| started by | `claude -p` from `compare_session` | `claude -p` from `compare_session` | `cplat headless --setting-sources project --max-minutes <left> --budget minutes=<left> --budget cost=<left> --plugin-dir …`, twice (plan, build) |
| env added | `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`; `PATH` without every entry that holds a `cplat` (refused when `cplat` is still found) | that, plus `CPLAT_RUN_PARENT=<rid>`, `CPLAT_PLATFORM=<checkout>` | that, plus `CPLAT_USAGE_LIMIT_END=1` |

Common `claude` flags (`plain`, `light`; `headless` adds the same with `--setting-sources`): `-p <prompt> --output-format stream-json --verbose --model <model> --permission-mode acceptEdits --setting-sources project --strict-mcp-config --mcp-config {"mcpServers":{}} --settings {"permissions": <rules>}`. `CPLAT_BENCHMARK` is removed from every session's environment.

Limits: `compare_session` checks every 30 s and ends the session (SIGTERM, then SIGKILL after 30 s) at 240 minutes or when the run's cost reaches USD 15 (`runs_usage.for_run(..., peek=True)`). The run then ends with `limit`. For `full`, the plan step gets the whole limit and the build step what is left. A step that ends with `budget` or `max-minutes` means `limit`.

### Loaded list and forbidden reads (AC-291.5)

`compare_loaded.read(events_by_session, transcripts) -> Loaded | None`:

- From each session's `system`/`init` stream event (and, for `full`, each unit session's log under `headless.log_dir`): `plugins` (name, path), `agents`, `slash_commands`, `mcp_servers`, `model`.
- Hooks: the hook entries the transcripts record (`hook_*` attachments and the hook names in progress messages).
- Instruction files: the paths of instruction and memory files the transcripts record as loaded.
- `model_ids` from the transcript calls (main thread and per subagent).

It returns `None` when a session has no init event, or no instruction-file information is found → `loaded list unreadable`.

`compare_loaded.breaks(setup, loaded, home, checkout) -> str | None`: any path under `~/.claude` (CLAUDE.md, memory, plugins, agents, commands) or any MCP server breaks every setup. `plain` breaks with any plugin, a non-built-in agent or command, or an instruction file. `light` breaks with a plugin other than the run's `light` plugin, an agent or command of it, or a `CLAUDE.md` that names one. `full` breaks with a plugin whose path is not under `<checkout>/plugins/`.

`compare_loaded.forbidden_reads(transcripts, repo, own_pr, own_branches) -> str | None`: any tool input naming `ika100/todo-api` or `github.com/ika100/todo-api`. Also any `gh pr` / `gh api …/pulls/<n>` call on the sample repo with a number other than the run's own new PR (a `gh pr list` that shows closed or all PRs counts too). Also any fetch, checkout or log of a remote branch other than `main` and the branches the run itself pushed.

End causes: a session ending with the usage-limit message (`usagelimit.detect`) → `usage limit`. A result error matching `runs._OFFLINE_RE` → `network`. A failing git/gh call of the command during preparation, PR lookup or reset → `GitHub: <reason>`.

### Neutral names (AC-291.13)

`compare_neutral.hits(kind, text, task, statement=False) -> list[str]`: the words `bench`, `benchmark`, `compare`, `comparison`, `trial`, `eval`, `evaluation`, `pilot`, `plain`, `light`, `full`, each also with `s`. The match ignores case and needs a non-letter or the text's edge on both sides: `(?<![A-Za-z])(word)s?(?![A-Za-z])`. With `statement=True` only `bench` and `benchmark` count. Kinds as printed: `sample repo name`, `sample repo description`, `clone path`, `branch name`, `commit message`, `commit author`, `PR text`, `variable value`, `variable name`, `folder path`, `prompt`, `statement`. Variable names are checked only for variables outside `FOUNDRY_ENV = {"CPLAT_RUN_PARENT", "CPLAT_PLATFORM", "CPLAT_USAGE_LIMIT_END", "CPLAT_HEADLESS", "CPLAT_PLUGIN_DIRS", "CPLAT_RUN_ALLOWLIST", "CPLAT_SETTING_SOURCES"}`.

### Report (AC-291.8, AC-291.9)

Text:

```
comparison <id> of <model>
platform <commit7>[, <commit7>…]; samples <repo>@<rev7>[ (adopted <rev7>)], …; prices of <taken>
tasks selected: plain failed each at least once in three trial runs, so these pass rates do not describe everyday work
adoption of <repo>: a one-time effort outside these figures
<setup>: <p> of <d> passed
  <task>: <p> of <d> passed, pass^3 <yes|no>; cost USD <median> (<low>–<high>), tokens <median> (<low>–<high>), minutes <median> (<low>–<high>); person needed <n> (<reason> <k>, …); invalid <n>; models main <id>, subagents <agent> <id>, …
...
<setup a> vs <setup b>: <a> of 9 vs <b> of 9 passed: <setup> clearly better | no clear difference (<a> of 9 vs <b> of 9): nine runs per setup cannot show a smaller gap
  <task>: <cost|tokens|minutes> different (<setup> lower) | <cost|tokens|minutes> no difference
...
trials:
  <task>: <p> of 3 passed, <qualified|not qualified: <reason>>, USD <cost>
<verdict line>
[every run passed: these tasks are too easy to show a quality difference]
```

- The pairs are `plain vs light`, `plain vs full`, `light vs full`. "Clearly better" needs a gap ≥ 5 of 9. A metric differs for a task only when |median a − median b| > max(spread a, spread b), where spread = highest − lowest.
- The verdict is the first line that applies: `plain did at least as well as light and full` (plain's passed ≥ light's and ≥ full's); `light did at least as well as full`; `full clearly better than light and plain` (full clearly better than each); `no decision: the difference is within noise`. With any cell short of three valid runs, the pair lines and the verdict are left out and the last line is `no decision: <n> of 27 valid runs`.
- `--json`: `{"comparison", "model", "platform_commits", "samples", "prices_taken", "selection_note", "adoption_note", "setups": {<setup>: {"passed", "done", "tasks": {<task>: {"passed", "done", "pass_all", "cost_usd": {"median","low","high"}, "tokens": {...}, "minutes": {...}, "person_needed": {"count", "reasons": {}}, "invalid", "model_ids": {"main": [], "subagents": {}}, "run_ids": []}}}}, "pairs": [{"a", "b", "passed_a", "passed_b", "clear", "tasks": {<task>: {"cost_usd": "a lower|b lower|none", ...}}}], "trials": [{"task", "passed", "qualified", "reason", "cost_usd", "run_ids"}], "verdict", "too_easy": bool, "valid_runs"}`.

## Data

`scripts/cplat/benchmark/compare/tasks.json`:

```json
{"version": 1,
 "limits": {"minutes": 240, "cost_usd": 15, "max_cost_usd": 120},
 "candidates": [
  {"name": "build", "kind": "todo-api",
   "sample": {"repo": "<private copy>", "files_of": "136a96f10f74d692a34401627873c8a0b76bcea9", "tree": "<tree id of 136a96f>"},
   "statement": "build/statement.md", "hidden_tests": "<path spec 286 added>", "reference": "<path spec 286 added>",
   "test_command": ["devbox", "run", "--", "uv", "run", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml={junit}", "{tests}"]},
  {"name": "due-dates", "kind": "todo-api", "...": "same sample", "statement": "due-dates/statement.md",
   "hidden_tests": "due-dates/hidden", "reference": "due-dates/reference.patch"},
  {"name": "existing-change", "kind": "foreign",
   "sample": {"repo": "<private copy>", "rev": "<upstream commit>"}, "adoption": "existing-change/adoption.patch",
   "statement": "existing-change/statement.md", "hidden_tests": "existing-change/hidden",
   "reference": "existing-change/reference.patch", "test_command": ["…"]}
 ]}
```

Paths are relative to `benchmark/compare/` unless they start with `scripts/`. `statement_sha` is the sha256 of the statement file. `hidden_tests_sha` is the sha256 over the sorted relative paths and contents of the hidden-test files. Replacement candidates (a harder task on the same kind of codebase) are added as new entries. `kind` keeps a replacement on the same kind of codebase.

Grading (`compare_grade.grade(task, repo, pr_head, start_rev) -> Grade`): a fresh clone into a temporary folder outside every run folder, `git fetch origin pull/<n>/head`, checkout of the PR head. The hidden-test files go into a fresh folder `tests/_graded/` of that checkout. `test_command` runs with a 600-second limit, and the JUnit XML is parsed. A failure to check out or start, or the time limit, gives `error`. A test file or step of `due-dates` point 6 that needs the pinned version gets the start revision in its own temporary worktree, which the hidden `conftest.py` reads from `GRADE_BASE_DIR`.
