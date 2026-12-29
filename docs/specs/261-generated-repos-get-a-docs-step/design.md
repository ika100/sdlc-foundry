# Design — 261 Generated repos get a docs step

## Decisions

- **The decision is cplat's, as for the UX step (spec 219).** New module `scripts/cplat/spec_docs.py`, subcommand
  `cplat spec docs <id> [--json]`. The checks run in this order, and the first that applies decides:
  1. the repo's shape has no `docs_writer` flag (or there is no shape): `none`, source `shape` (AC-261.4);
  2. `.platform-settings.yml` has `docs: none`: `none`, source `settings` (AC-261.14);
  3. the spec's front matter has `docs: needed|none`: that value, source `spec` (AC-261.1);
  4. the detector: `needed` when an active criterion matches the word list (AC-261.2), else `none`, source `detector`.
  The detector works per criterion (`matched(spec) -> {AC id: [words]}`), because the docs check and the reviewer need
  to know which criteria a consumer sees, not only whether one does.
- **Registry flag.** `shapes.yml` gets `docs_writer: true` on `service-python`, `service-java`, `service-go`,
  `service-typescript`, `service-dotnet` and `web-nextjs`. `scripts/shapes.py check` refuses the flag when
  `plugins/<plugin>/agents/docs-writer.md` is missing, and on a library or non-deployable shape, because libraries are a
  non-goal (A3). `shapecmd.agents_for` adds `agents["docs-writer"] = "<plugin>:docs-writer"` for a flagged shape. The
  `svc` plugin hosts `platform` and `library-python` too; neither is flagged, so neither routes the agent.
- **One agent per plugin.** `docs-writer.md` in `svc`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet` and `web`:
  `model: sonnet`, tools `Read, Write, Edit, Glob, Grep`, about 2 KB each, with one framework line per plugin (A1). The
  web agent writes for website users (Features, Usage); the service agents write for API consumers (Features, Usage,
  `docs/api.md`).
- **The step runs in Phase 4 of `/component:build`, after `verification.md` is committed (A7).** `build.md` gets a
  single step that points to the new reference `plugins/component/references/build-docs.md`, so the build prompt grows
  by one line and a run with no docs step reads nothing more. `/component:ship` runs build Phases 0–6, so it gets the
  step with no change of its own. `/component:fix` is not touched (non-goal).
- **cplat checks the diff, not the agent.** `cplat component build docs <id> --start | --check | --restore`
  (new module `scripts/cplat/builddocs.py`, called from `buildcmd.main` like `tests`, `deps` and `reviewed`). `--start`
  opens the run phase `build:docs` (a new build marker between `build:verify` and `build:image`), exports the OpenAPI
  document, records the base commit and prints the brief. `--check` allows only text inside the blocks of `README.md`
  and the whole of `docs/api.md`, refuses a change to `docs/openapi.json`, and commits the docs when they pass.
- **OpenAPI export through a devbox script.** cplat runs `devbox run openapi-export` when the repo's `devbox.json`
  defines that script. Only the `service-python` template ships it, because FastAPI is the one template framework that
  serves an OpenAPI document as generated (Fastify, Spring Boot, chi and the ASP.NET minimal API template add none).
  The script belongs to the template's recipes, so `/platform:update` brings it to existing repos; a repo of any shape
  can define its own. There is no registry key for this, because the script itself says that the repo can export.
- **Criteria named by hidden comments.** Each entry in a docs block ends with `<!-- covers: AC-<NNN>.<n>[, …] -->`.
  GitHub does not render HTML comments, so readers do not see the ids, and cplat can compute which criteria the docs
  name without the help of an agent. A criterion the detector matched that no block names is listed as `missing`. The
  reviewer records it as a deviation, never as `not met` (AC-261.9).
- **Reviewer docs mode.** The reviewer runs a second short pass (`**Docs mode.**`, `model: "sonnet"`), with the
  `--check --json` output and the docs diff as inputs. It adds a `## Docs` section to `verification.md`, with one line
  `Docs updated: <ids>` and one deviation row per missing criterion. It does not repeat the criteria review.
- **The system README block is cplat's, with no agent (A4).** New module `scripts/cplat/system_readme.py`.
  `gitops.render(repo)`, which every component add, set, remove and promote command calls after it writes
  `system.yaml`, then rewrites the block from `model.load_dir`. `gitops.open_pr` stages `README.md` together with the
  generated folders, and `gitops.discard_changes` restores it. URLs come from the new function `model.docs_url`, which
  formats the host the way `_url` does but writes no port for a `*.localhost` host. A port would come from
  `LOCAL_HTTP_PORT` or docker and differ between machines, and the README must render the same everywhere.
- **Measurement by phase window.** The benchmark (AC-261.12) and the journey measure (AC-261.13) count the step's tokens
  over the time windows of the build runs' `build:docs` phases, using `runs_usage.for_run` and `journey_measure.tokens`
  as they already do for passes and steps. A role filter would not work: the docs-mode reviewer is `svc:reviewer`, the
  same role as the main review, but both passes belong to the step.
- **Kill check.** The kill threshold is `DOCS_KILL_SHARE = 0.05` (A5). `cplat platform runs journey measure ...
  --docs-correct yes|no` records the verdict. When the share is above the threshold and the answer is not `yes`, the
  journey record gets the verdict `remove` and the command opens one issue in the platform repo through
  `feedback.create_issue`, and only when no open issue with the same title exists.
- **ADR.** The pattern outlives this feature: platform-owned blocks inside a project-owned README, and a shape that opts
  in to a conditional step through the registry while cplat decides per spec. See
  [ADR-174](../../adr/174-readme-docs-blocks-written-by-a-conditional-step.md); task t6 created it with
  `cplat adr add readme-docs-blocks-written-by-a-conditional-step --decision "Generated repos' README holds delimited
  blocks that only cplat (system table) or the docs-writer step (features, usage) rewrite; a shape opts in with
  docs_writer and cplat spec docs decides per spec"`, then fills in its MADR sections.
- Departs from note "the `ux` step in `plugins/component/commands/plan.md` for the conditional call": the docs step runs
  in `build.md` (through `build-docs.md`), not in `plan.md`. It documents what was built, which is only known after
  verification (A7). The way it is called follows the ux step: `cplat spec docs`, then the agent when the answer is
  `needed`.
- Departs from note "`templates/gitops-app/README.md.jinja` lists no components": since spec 248 that template is
  `templates/system/README.md.jinja`. The empty system block goes there, and cplat writes it in old repos too.
- **Cost risk.** The step adds tokens to the `build` benchmark, which the eval gate holds to at most 1.5× the median of
  the base version. A Sonnet agent with a short brief, and a reviewer pass that reads one JSON and one diff, keep the
  step small. The task t8 benchmark measures the actual cost.

## Modules

| Module | Responsibility | New / changed |
|---|---|---|
| `scripts/cplat/spec_docs.py` | `decide`, `matched`, `field_errors`, `disagreement`, `cplat spec docs` | new |
| `scripts/cplat/spec.py` | registers `docs`; `check` calls `spec_docs.field_errors`; `check` CLI prints `spec_docs.disagreement` warnings | changed |
| `scripts/cplat/settings.py` | `docs_opt_out(repo) -> bool` (`docs: none` in `.platform-settings.yml`) | changed |
| `shapes.yml`, `scripts/shapes.py`, `scripts/cplat/shapecmd.py`, `scripts/cplat/stages.py` | flag, its check, routing, Build stage agent list | changed |
| `plugins/<p>/agents/docs-writer.md` (6) + `docs/rules/plugins/<p>/agents/docs-writer.yml` | the agent and its rule entries | new |
| `scripts/cplat/builddocs.py`, `scripts/cplat/buildcmd.py`, `scripts/cplat/runs.py` | `cplat component build docs`; the `build:docs` marker | new / changed |
| `scripts/cplat/system_readme.py`, `scripts/cplat/gitops.py`, `scripts/cplat/model.py` | system README block, written on every render; `docs_url` | new / changed |
| `scripts/cplat/runs_bench.py`, `scripts/cplat/journey_measure.py` | `docs_step` in benchmark and journey records; kill check | changed |
| templates (service-*, web-nextjs, system) | empty blocks in README, `openapi-export` (service-python), one CLAUDE.md line | changed |
| `build.md`, `build-docs.md`, `reviewer.md`, `product-manager.md`, spec-format `spec.md` / `verification.md` | the step, docs mode, the `docs:` field | changed / new |

## Contract

### `cplat spec docs <id> [--json]` (exit 0)

```json
{"spec": "<NNN>-<slug>", "docs": "needed" | "none",
 "source": "shape" | "settings" | "spec" | "detector",
 "reason": "<one line>",
 "matched": {"AC-<NNN>.<n>": ["<word>", "..."]}}
```

`matched` always holds the detector's result over the active criteria. It is `{}` when nothing matched, and also
`{}` when the source is `shape` or `settings`. Reasons, verbatim apart from the placeholders:

- shape: `<shape> has no docs step` / `no shape has no docs step`
- settings: `docs: none is set in .platform-settings.yml`
- spec: `docs: <value> is set in spec.md`
- detector, needed: `a criterion changes what a consumer or user sees: <word> (<AC>)[, <word> (<AC>)]...` (each
  criterion with its first matched word, in criterion order)
- detector, none: `no active criterion changes an endpoint, flag, configuration key or visible behaviour`

Text mode: `<spec>: <docs> — <reason>`.

The detector (`spec_docs.WORDS`, case-insensitive) runs on each active criterion line:

- endpoints: `` `?(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) /[^\s`]*`? `` (the matched word is the method and path),
  `endpoints?`, `routes?`, `API`, `status code`, `responds?`, `response`, `request body`, `query parameters?`,
  `problem\+json`, `returns? \d{3}`;
- command-line flags: `` `--[a-z][\w-]*` ``, `command-line flags?`, `flags?`, `subcommands?`;
- configuration: `configuration keys?`, `config keys?`, `settings? keys?`, `environment variables?`, `env vars?`, and a
  backticked `UPPER_SNAKE` name with at least one underscore;
- visible behaviour: any word `spec_ux.visible_word` returns.

### Front matter and settings

- `spec.md`: `docs: needed | none` (optional). Any other value makes `cplat spec check` fail with
  `spec.md: docs must be one of needed, none (got <value>)`.
- `.platform-settings.yml`: `docs: none` (optional). Any other value raises
  `PlatformError("<path>: docs must be none, got '<value>'")`.
- `cplat spec check` warning, printed for each spec whose field the detector contradicts (exit code unchanged):
  `WARNING: <spec>: docs: <field> is set in spec.md, but the detector answers <answer>` followed by
  ` (matched: <word> (<AC>), ...)` when the detector answers `needed`, or ` (no criterion matched)` when it answers
  `none`.

### Registry and routing

- `shapes.yml`: `docs_writer: true` (optional, boolean).
- `scripts/shapes.py check` errors: `<id>: docs_writer needs the agent plugins/<plugin>/agents/docs-writer.md (spec 261)`
  and `<id>: docs_writer is only for deployable, non-library shapes (spec 261)`.
- `cplat shape`: `agents["docs-writer"] = "<plugin>:docs-writer"` for a flagged shape. Other shapes have no such key.

### `cplat component build docs <id> --start [--json]`

1. Refuses with exit 1 when `cplat spec docs` answers `none`, printing `ERROR: <spec>: no docs step (<reason>)`.
2. `runs.mark(repo, "build:docs")`.
3. When `devbox.json` defines `shell.scripts.openapi-export`, runs `devbox run openapi-export`, which writes
   `docs/openapi.json`. A non-zero exit raises `PlatformError("openapi-export failed: <last line>")`. When the file
   changed, it commits only that file: `docs(api): export the OpenAPI document for <spec>` (signed off).
4. Writes the state file `$(git rev-parse --git-path cplat-docs-<spec>.json)` as
   `{"base": <HEAD sha>, "openapi": "docs/openapi.json" | null, "openapi_sha256": <hex> | null}`.
5. Prints the brief (text mode prints the same keys as `key: value` blocks):

```json
{"spec": "<id>", "base": "<sha>", "shape": "<shape>", "audience": "consumers" | "users",
 "openapi": "docs/openapi.json" | null,
 "criteria": [{"id": "AC-…", "text": "<full criterion>"}],
 "matched": {"AC-…": ["<word>"]},
 "contract": "<design.md ## Contract section verbatim>" | "none",
 "diff_stat": "<git diff --stat BASE_REF..HEAD, BASE_REF = merge-base main HEAD>"}
```

`audience` is `users` for `web-nextjs` and `consumers` for any other shape.

### `cplat component build docs <id> --check [--json]`

The check compares the working tree (tracked changes and untracked files) with `base` from the state file. A missing
state file is exit 1 with `ERROR: run --start first`. The rules:

- Any changed path other than `README.md` and `docs/api.md` is an error: `<path>: the docs step may change only
  README.md blocks and docs/api.md`.
- `docs/openapi.json` differs from `openapi_sha256` (or was created or removed): `docs/openapi.json: written by cplat,
  not the agent`.
- `README.md`: the text outside the blocks must be unchanged. With every `<!-- docs:<name> -->` … `<!-- /docs:<name> -->`
  span removed (markers included) from both versions and trailing whitespace stripped, the two texts must be equal.
  A block that is new in the change must come after the last line outside any block. Errors: `README.md: text outside
  the docs blocks changed (first difference at line <n>)`, `README.md: a new block must be added at the end`,
  `README.md: unbalanced marker <marker>`, and `README.md: unknown block <name>` (only `features` and `usage` exist).
  A missing `README.md` may be created holding only blocks.
- `docs/api.md`, when `openapi` is set and `docs/api.md` exists: it must contain a Markdown link to `openapi.json`, or
  the check fails with `docs/api.md: must link to openapi.json`.
- Exit 1 lists each error as `FAIL <file>: <why>`. Exit 0 stages and commits `README.md` and `docs/api.md` as
  `docs: user docs for <spec>` (signed off) and prints `OK docs: <files>; covers <ids>; missing <ids|none>`.

JSON output:

```json
{"ok": true | false, "files": ["README.md", "docs/api.md"],
 "errors": [{"file": "<path>", "why": "<text>"}],
 "covers": ["AC-…"], "missing": ["AC-…"], "commit": "<sha>" | null}
```

`covers` lists the active criterion ids that appear in a README block or in `docs/api.md`. `missing` lists the keys of
`matched` that are not in `covers`.

### `cplat component build docs <id> --restore`

Restores every path changed since `base` to its state at `base` (tracked files) and removes untracked files the step
created. It never touches commits. Prints `RESTORED <n> file(s)`. The build goes on without docs, and the reviewer
records the step as failed.

### README blocks (generated component repos)

```markdown
<!-- docs:features -->
## Features

- **Count todos** — `GET /todos/count` answers how many todos exist. <!-- covers: AC-900.1, AC-900.2 -->
<!-- /docs:features -->

<!-- docs:usage -->
## Usage

    curl https://<host>/todos/count   # {"count": 3}
<!-- covers: AC-900.1 -->
<!-- /docs:usage -->
```

`docs/api.md` (services, written whole by the agent): `# API`, a link `[OpenAPI document](openapi.json)` when exported,
then one `##` section per endpoint with its method and path, request, responses and errors, each followed by its
`<!-- covers: … -->` comment.

### Docs-writer agent

Inputs: `<project-map>`, the brief of `--start` verbatim, `SPEC_DIR`. It edits only the README blocks and
`docs/api.md`, rewrites existing block entries to describe the current behaviour, keeps entries of earlier specs, and
creates a missing block at the end of `README.md`. It does not commit. Reply:

```
DOCS: <files changed>
COVERS: <AC ids> | none
BLOCKERS: <one line each> | none
```

### Build step (`build-docs.md`)

When `agents.docs-writer` is present: `cplat spec docs <id> --json`. On `needed`: `--start`, then the agent (`model:
"sonnet"`) with the brief, then `--check`. On FAIL, the agent gets the lines once; a second FAIL leads to `--restore`.
Then the reviewer in docs mode with `DOCS CHECK` (the `--check --json` output, or `restore` after `--restore`), and
`cplat platform runs agent spawned <role>` after each. Commit `docs(spec): docs step of <spec_id>`. On `none`: one line
`docs step: none — <reason>` in the phase summary.

### Reviewer docs mode

Inputs: `SPEC_DIR`, `DOCS CHECK`. It adds to `verification.md`:

```markdown
## Docs

Docs updated: AC-900.1, AC-900.2

| Criterion | Deviation |
|---|---|
| AC-900.3 | matched by the detector (`DELETE /todos/count`), not named in the docs blocks |
```

After a `restore` the section reads `Docs step failed: <the FAIL lines>`. Reply: `DOCS: updated <ids> | failed` and
`DEVIATIONS: <ids> | none`. No criterion verdict changes in this pass.

### System README block

`system_readme.write(repo) -> bool` (True when `README.md` changed). Markers `<!-- system:overview -->` …
`<!-- /system:overview -->`. A missing block goes at the end, and a missing `README.md` is created holding only the
block. Content, sorted by name, with environments in `dev, staging, prod` order:

```markdown
<!-- system:overview -->
## Components

| Component | Type | Repo | Environments |
|---|---|---|---|
| todo-api | service | ika100/todo-api | dev, staging |

## Environments

dev, staging, prod

## URLs

| Component | Environment | URL |
|---|---|---|
| todo-api | dev | http://todo-api.todo.dev.localhost |

Hosts ending in `.localhost` answer on the local cluster's Gateway port.
<!-- /system:overview -->
```

The URL list holds every instance whose `model.docs_url(system, component, environment)` is not `None`. When the list
is empty, the table becomes the line `No component is exposed.` The note on `.localhost` appears only when such a URL
is listed.

### Benchmark and journey records

- The benchmark record gets `benchmark.docs_step`: `{"ran": false}` or `{"ran": true, "tokens": int, "cost_usd": str,
  "duration_s": float, "share": float}`. `share` is the step's tokens divided by the run's tokens, rounded to 3 places.
  The command prints `  docs step: <tokens> tokens (<share×100>% of the run), <duration_s>s` or `  docs step: did not
  run`.
- `cplat platform runs journey measure ... [--docs-correct yes|no]` adds `docs_step`: `{"ran", "tokens", "share",
  "duration_s", "correct": true | false | null, "verdict": "keep" | "remove" | "unjudged"}`. The verdict is `remove`
  when `share > 0.05` and `correct` is not `true`; `unjudged` when `share > 0.05` and `--docs-correct` was not given;
  `keep` otherwise. With `--journey`, the journey record gets it as a follow-up (`runs.followup(..., "docs_step",
  ...)`). On `remove` it opens the issue `Remove the docs step: journey <run> spent <share>% of its tokens on it`,
  unless an open issue with that title exists.
