---
spec_id: 261-generated-repos-get-a-docs-step
shape: platform
spec_hash: 473ee5289740
summary: "cplat decides the docs step (spec field, detector, shape flag, opt-out), checks and commits the docs blocks, exports OpenAPI and writes the system README table; six Sonnet docs-writer agents, build/reviewer/PM prompts, measurement and kill check"
tasks:
  - id: t0
    title: "service-python template: the openapi-export devbox recipe"
    files: [templates/service-python/devbox.json]
    covers: []
    parallel_safe: true
    depends_on: []
    done: true
  - id: t1
    title: "cplat spec docs: the docs field, the detector, the settings opt-out and the check warning"
    files: [scripts/cplat/spec_docs.py, scripts/cplat/spec.py, scripts/cplat/settings.py]
    covers: [AC-261.1, AC-261.2, AC-261.3, AC-261.4, AC-261.14]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Registry flag, its check and routing, and the six docs-writer agents"
    files: [shapes.yml, scripts/shapes.py, scripts/cplat/shapecmd.py, scripts/cplat/stages.py, plugins/svc/agents/docs-writer.md, plugins/svc-java/agents/docs-writer.md, plugins/svc-go/agents/docs-writer.md, plugins/svc-ts/agents/docs-writer.md, plugins/svc-dotnet/agents/docs-writer.md, plugins/web/agents/docs-writer.md, docs/rules/plugins/svc/agents/docs-writer.yml, docs/rules/plugins/svc-java/agents/docs-writer.yml, docs/rules/plugins/svc-go/agents/docs-writer.yml, docs/rules/plugins/svc-ts/agents/docs-writer.yml, docs/rules/plugins/svc-dotnet/agents/docs-writer.yml, docs/rules/plugins/web/agents/docs-writer.yml]
    covers: [AC-261.4, AC-261.5, AC-261.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: "cplat component build docs --start/--check/--restore and the build:docs marker"
    files: [scripts/cplat/builddocs.py, scripts/cplat/buildcmd.py, scripts/cplat/runs.py]
    covers: [AC-261.6, AC-261.7, AC-261.8, AC-261.9, AC-261.14]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: "Templates: empty docs blocks, the system block, the openapi-export row in service-python's CLAUDE.md"
    files: [templates/service-python/CLAUDE.md, templates/service-python/README.md, templates/service-go/README.md.jinja, templates/service-go/CLAUDE.md.jinja, templates/service-java/README.md.jinja, templates/service-java/CLAUDE.md.jinja, templates/service-typescript/README.md.jinja, templates/service-typescript/CLAUDE.md.jinja, templates/service-dotnet/README.md.jinja, templates/service-dotnet/CLAUDE.md.jinja, templates/web-nextjs/README.md.jinja, templates/web-nextjs/CLAUDE.md.jinja, templates/system/README.md.jinja]
    covers: [AC-261.8, AC-261.10, AC-261.14]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: "System README block rewritten on every render"
    files: [scripts/cplat/system_readme.py, scripts/cplat/gitops.py, scripts/cplat/model.py]
    covers: [AC-261.10]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t6
    title: "Build step reference, reviewer docs mode, PM docs field, register entries, docs, ADR and versions"
    files: [plugins/component/commands/build.md, plugins/component/references/build-docs.md, docs/rules/plugins/component/commands/build.yml, docs/rules/plugins/component/references/build-docs.yml, plugins/svc/agents/reviewer.md, docs/rules/plugins/svc/agents/reviewer.yml, plugins/svc/agents/product-manager.md, docs/rules/plugins/svc/agents/product-manager.yml, plugins/svc/skills/spec-format/references/spec.md, plugins/svc/skills/spec-format/references/verification.md, plugins/component/README.md, plugins/svc/README.md, plugins/svc-java/README.md, plugins/svc-go/README.md, plugins/svc-ts/README.md, plugins/svc-dotnet/README.md, plugins/web/README.md, plugins/component/.claude-plugin/plugin.json, plugins/svc/.claude-plugin/plugin.json, plugins/svc-java/.claude-plugin/plugin.json, plugins/svc-go/.claude-plugin/plugin.json, plugins/svc-ts/.claude-plugin/plugin.json, plugins/svc-dotnet/.claude-plugin/plugin.json, plugins/web/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/AGENTS.md, docs/adr/, docs/changelog.d/261-generated-repos-get-a-docs-step.added.md]
    covers: [AC-261.6, AC-261.9, AC-261.11]
    parallel_safe: true
    depends_on: [t1, t2, t3]
    done: true
  - id: t7
    title: "docs_step in benchmark and journey records, and the kill check"
    files: [scripts/cplat/runs_bench.py, scripts/cplat/journey_measure.py]
    covers: [AC-261.12, AC-261.13]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t8
    title: "Run the benchmarks and raise the prompt baseline"
    files: [docs/rules/register.yml]
    covers: [AC-261.11, AC-261.12]
    parallel_safe: true
    depends_on: [t6, t7]
    done: true
---

# Plan — 261 Generated repos get a docs step

See [design.md](design.md): its Contract is binding for every task. t0 runs before the acceptance tests (a recipe-only
change, `covers: []`); then levels: t1, t2, t4, t5, t7 → t3 → t6 → t8.

## t0 — service-python template: the openapi-export devbox recipe

**Files:** templates/service-python/devbox.json
**Covers:** none (the build runs it before the acceptance tests; AC-261.8's template test uses it)
**Goal:** a rendered service-python repo can export its OpenAPI document with `devbox run openapi-export`, which
`cplat component build docs --start` (t3) runs when the recipe exists.

**Implementation notes:**
- Add the recipe `"openapi-export": "mkdir -p docs && uv run python -c \"import json; from {{ module_name }}.main import app; open('docs/openapi.json', 'w').write(json.dumps(app.openapi(), indent=2, sort_keys=True) + '\\n')\""` beside the other recipes; keep the file valid JSON after rendering.
- Change nothing else in the file; `/platform:update` brings the recipe to existing repos because the template's recipes are update-owned.

**Done when:** a rendered service-python repo (`copier copy ./templates/service-python /tmp/x --defaults --data project_name=test-svc --data module_name=test_svc`) has a valid `devbox.json` and `devbox run openapi-export` writes a valid `docs/openapi.json`.

## t1 — cplat spec docs: the docs field, the detector, the settings opt-out and the check warning

**Files:** scripts/cplat/spec_docs.py, scripts/cplat/spec.py, scripts/cplat/settings.py
**Covers:** AC-261.1, AC-261.2, AC-261.3, AC-261.4, AC-261.14
**Goal:** `cplat spec docs <id> [--json]` answers `needed` or `none` with source, reason and per-criterion matches as
the design's Contract states, and `cplat spec check` validates the field and warns on disagreement.

**Implementation notes:**
- `spec_docs.py` follows `spec_ux.py`: `VALUES`, `WORDS` (the design's word list, compiled), `matched(spec) -> dict[str, list[str]]` over active criteria only (reuse `specmod.AC_LINE` as `spec_ux._visible_word` does), `field_errors(meta)`, `disagreement(spec) -> str | None`, `decide(root, spec) -> dict`, `add_parser(sub)`, `run(root, ref, as_json)`.
- `decide` order: shape flag (`core.registry.get(shape).get("docs_writer")`), then `settings.docs_opt_out(root)`, then the spec field, then the detector. Fill `matched` for the spec and detector sources.
- The visible-behaviour group calls `spec_ux.visible_word` on the criterion text; endpoint, flag and config groups come first, so that the reason names the most specific word.
- `settings.docs_opt_out(repo) -> bool`: reads `docs` from the committed `.platform-settings.yml` only (as `failure_summary` does); `none` → True, absent → False, anything else → `PlatformError` with the design's text.
- `spec.py`: `check()` adds `spec_docs.field_errors(meta)` beside the ux line; `main` registers `spec_docs.add_parser(sub)` and routes `ns.cmd == "docs"`; the `check` command prints `WARNING: …` from `spec_docs.disagreement(s)` in the loop that prints `size_warning`, leaving the exit code alone.

**Done when:** the acceptance tests of AC-261.1–AC-261.4 and the settings half of AC-261.14 pass (AC-261.4 for a flagged shape needs t2's registry flag; the unflagged and no-shape cases pass now); `cplat spec docs 261` in this repo answers `none — platform has no docs step`.

## t2 — Registry flag, its check and routing, and the six docs-writer agents

**Files:** shapes.yml, scripts/shapes.py, scripts/cplat/shapecmd.py, scripts/cplat/stages.py, plugins/{svc,svc-java,svc-go,svc-ts,svc-dotnet,web}/agents/docs-writer.md, docs/rules/plugins/{svc,svc-java,svc-go,svc-ts,svc-dotnet,web}/agents/docs-writer.yml
**Covers:** AC-261.4, AC-261.5, AC-261.7
**Goal:** the five service shapes and `web-nextjs` declare `docs_writer: true`, the registry check guards it, `cplat shape`
routes `<plugin>:docs-writer`, and each of those plugins has the agent.

**Implementation notes:**
- `shapes.yml`: `docs_writer: true   # spec 261: /component:build runs <plugin>:docs-writer after verification for specs a consumer or user sees` on service-python, service-java, service-go, service-typescript, service-dotnet, web-nextjs.
- `shapes.py`: `_docs_writer_errors(sid, s)` beside `_ux_designer_errors`, with both error texts of the Contract (missing agent; library or non-deployable).
- `shapecmd.agents_for`: `if entry.get("docs_writer"): agents["docs-writer"] = f"{plugin}:docs-writer"`.
- `stages.py`: Build stage `agents` gains `"docs-writer (service and website specs a consumer or user sees)"`.
- Agent prompt (frontmatter `name: docs-writer`, `model: sonnet`, tools `Read, Write, Edit, Glob, Grep`), modelled on `plugins/web/agents/ux-designer.md`: inputs (the `--start` brief, `SPEC_DIR`, `<project-map>`); write only inside `<!-- docs:features -->` and `<!-- docs:usage -->` blocks of `README.md` and the whole `docs/api.md` (services); create a missing block at the end; end every entry with `<!-- covers: … -->` naming only active criteria; keep entries of earlier specs, rewrite those whose behaviour changed; link `openapi.json` from `docs/api.md` when the brief names it; never write `docs/openapi.json`; never commit; the reply block of the Contract. Each rule with its reason clause.
- Per plugin one framework line (FastAPI, Spring Boot, chi, Fastify, ASP.NET minimal API; Next.js for website users with no `docs/api.md`). Keep each file near 2 KB.
- One register file per agent under `docs/rules/plugins/<p>/agents/docs-writer.yml` (entry per rule sentence, `source: spec 261`); check with `cplat platform rules check --only <prompt>`.

**Done when:** acceptance tests of AC-261.5 pass; `scripts/shapes.py check` passes; `cplat platform rules check --only` passes for each agent (the size baseline is raised in t8).

## t3 — cplat component build docs --start/--check/--restore and the build:docs marker

**Files:** scripts/cplat/builddocs.py, scripts/cplat/buildcmd.py, scripts/cplat/runs.py
**Covers:** AC-261.6, AC-261.7, AC-261.8, AC-261.9, AC-261.14
**Goal:** cplat owns the step's mechanics: OpenAPI export before the agent, the brief, the diff check naming the file,
the covered and missing criteria, the commit, and the restore.

**Implementation notes:**
- `buildcmd.main`: `if argv and argv[0] == "docs": import builddocs; return builddocs.main(argv[1:])`.
- `runs.BUILD_MARKERS`: insert `"build:docs"` after `"build:verify"` (forward-only order holds).
- `--start`: refuse on `spec_docs.decide(...)["docs"] == "none"`; `runs.mark`; export when `devbox.json` `shell.scripts` has `openapi-export` (run through `core.run(..., repo_command=True)`); commit only `docs/openapi.json` when changed (`git commit -s`, `core.git_identity`); state file at `git rev-parse --git-path cplat-docs-<spec>.json`; brief per Contract (`contract` = the `## Contract` section of design.md via `specmod.sections`, else `none`; `diff_stat` against `git merge-base main HEAD`).
- `--check`: changed paths = `git diff --name-only <base>` plus `git ls-files --others --exclude-standard`; README rule implemented as `strip_blocks(text)` on both sides plus the order rule for new blocks; marker regex `<!--\s*(/?)docs:([a-z]+)\s*-->`; `covers` = `spec_ux.AC_REF` hits inside blocks and `docs/api.md`, intersected with active criteria; `missing` = `matched` keys minus `covers`; on pass commit `README.md` and `docs/api.md` (`docs: user docs for <spec>`, signed off).
- `--restore`: `git checkout <base> -- <tracked changed paths>`, delete untracked ones the diff lists; never `reset`.
- Text and JSON outputs exactly as the Contract.

**Done when:** acceptance tests of AC-261.6 (cplat side: refusal on `none`, brief), AC-261.7, AC-261.8 (export run, agent write refused, link required) and AC-261.9 (`covers`/`missing`) pass, and the AC-261.14 README-only-blocks case passes.

## t4 — Templates: empty docs blocks, the system block, the openapi-export row in service-python's CLAUDE.md

**Files:** templates/service-python/{CLAUDE.md,README.md}, templates/service-{go,java,typescript,dotnet}/{README.md.jinja,CLAUDE.md.jinja}, templates/web-nextjs/{README.md.jinja,CLAUDE.md.jinja}, templates/system/README.md.jinja
**Covers:** AC-261.8, AC-261.10, AC-261.14
**Goal:** new repos start with the blocks in a good place and the service-python guidance names the export recipe of
t0; existing repos are unaffected because README stays in `_skip_if_exists`.

**Implementation notes:**
- service-python `CLAUDE.md`: a row for `openapi-export` (t0's recipe) in its script table.
- Each service/web README: empty `<!-- docs:features -->`/`<!-- /docs:features -->` and `<!-- docs:usage -->`/`<!-- /docs:usage -->` pairs right after the description line, nothing between them.
- Each service/web CLAUDE.md: one Conventions line: the build's docs step rewrites only the text between `<!-- docs:* -->` markers in README.md and the file `docs/api.md`; own text goes outside the markers; `docs: none` in `.platform-settings.yml` turns the step off.
- `templates/system/README.md.jinja`: an empty `<!-- system:overview -->`/`<!-- /system:overview -->` pair after the first paragraph.
- Do not touch any `copier.yml` (non-goal: `_skip_if_exists` unchanged).

**Done when:** `devbox run smoke-service` passes; rendered templates hold balanced markers; the template parts of the AC-261.8, AC-261.10 and AC-261.14 tests pass.

## t5 — System README block rewritten on every render

**Files:** scripts/cplat/system_readme.py, scripts/cplat/gitops.py, scripts/cplat/model.py
**Covers:** AC-261.10
**Goal:** every command that renders `system.yaml` (component add, set, remove, promote) leaves the README's
`system:overview` block equal to the model, and no other README text changes.

**Implementation notes:**
- `model.docs_url(system, c, e) -> str | None`: same host formatting and `url_template` handling as `_url`, but `http://<host>` without a port for `*.localhost`; factor the shared host formatting into one helper so `_url` behaviour is unchanged.
- `system_readme.py`: `block(m: model.Model) -> str` (the Contract's tables, sorted, environments in `model.ENVIRONMENTS` order, libraries listed with their repo and no environments), `write(repo) -> bool` (find the app with `gitops.find_app`, `model.load_dir`, replace or append the block, create README when missing; write only when the text changes).
- `gitops.render(repo)`: after `scripts/render.py`, `system_readme.write(repo)`.
- `gitops.open_pr`: also `git add -- README.md`; `gitops.discard_changes`: also restore `README.md` (`git checkout -q -- README.md`, ignoring a missing file).
- No agent and no network call; deterministic output (no docker port lookup).

**Done when:** acceptance tests of AC-261.10 pass (add, set, remove, promote each rewrite the block; outside text byte-identical; block appended when missing).

## t6 — Build step reference, reviewer docs mode, PM docs field, register entries, docs, ADR and versions

**Files:** plugins/component/commands/build.md, plugins/component/references/build-docs.md, register files of build, build-docs, reviewer, product-manager, plugins/svc/agents/{reviewer,product-manager}.md, plugins/svc/skills/spec-format/references/{spec,verification}.md, the seven plugin READMEs and plugin.json files, .claude-plugin/marketplace.json, docs/AGENTS.md, docs/adr/, docs/changelog.d/261-generated-repos-get-a-docs-step.added.md
**Covers:** AC-261.6, AC-261.9, AC-261.11
**Goal:** the orchestrator runs the step as the Contract's "Build step" says; the reviewer records it; the
product-manager sets the field; every new rule has its register entry and reason.

**Implementation notes:**
- `build.md` Phase 4: one new step 6 after the verification commit: with `agents.docs-writer`, read `${CLAUDE_PLUGIN_ROOT}/references/build-docs.md` and follow it, so that only specs that need docs pay for it. Net growth one line.
- `build-docs.md` (new): `cplat spec docs <id> --json`; `none` → the summary line; `needed` → `cplat component build docs <id> --start --json`, the agent (`agents.docs-writer`, `model: "sonnet"`, `<project-map>` + the brief verbatim + `SPEC_DIR`), `cplat platform runs agent spawned docs-writer`, `--check --json`, one retry with the FAIL lines, then `--restore`; reviewer in `**Docs mode.**` (`model: "sonnet"`) with `DOCS CHECK`; `cplat platform runs agent spawned reviewer`; commit `docs(spec): docs step of <spec_id>`. Each rule with its reason.
- `reviewer.md`: a `**Docs mode.**` paragraph (inputs `SPEC_DIR`, `DOCS CHECK`; writes only the `## Docs` section of `verification.md`; a missing criterion is a deviation, never `not met`; reply `DOCS:` and `DEVIATIONS:`).
- `verification.md` reference: the `## Docs` section format.
- `product-manager.md`: one sentence: set `docs: needed` when a criterion adds or changes an endpoint, flag, configuration key or what a consumer or user sees, else `docs: none`, because the build documents only what the field asks and `cplat spec check` warns when the detector disagrees. `spec.md` reference: the `docs:` front-matter line beside `ux:`.
- Register: new `docs/rules/plugins/component/references/build-docs.yml`; new entries in build, reviewer, product-manager yml (next free `R<n>`, `source: spec 261`). Run `cplat platform rules check`; the size failure alone is left for t8.
- ADR: `cplat adr add readme-docs-blocks-written-by-a-conditional-step --decision "<the design's ADR line>"`, fill its MADR sections, link it from design.md Decisions; `docs/adr/README.md` row (written by the command or by hand as the README requires).
- `docs/AGENTS.md`: the docs step in the build flow and the agent table. Plugin READMEs: the new agent (svc*, web) and the step (component).
- Minor version bump in `plugin.json` and `marketplace.json` for component, svc, svc-java, svc-go, svc-ts, svc-dotnet, web. Changelog fragment `docs/changelog.d/261-generated-repos-get-a-docs-step.added.md` (format in its README).

**Done when:** `cplat platform rules check` passes apart from the prompt-size baseline; `cplat platform pr-check` fragment and version rules pass; structure tests (`points_to(BUILD, "plugins/component/references/build-docs.md")`) pass.

## t7 — docs_step in benchmark and journey records, and the kill check

**Files:** scripts/cplat/runs_bench.py, scripts/cplat/journey_measure.py
**Covers:** AC-261.12, AC-261.13
**Goal:** the benchmark record and the journey record show the docs step's tokens, time and share; a journey over the
5 % threshold without correct docs opens one issue to remove the step.

**Implementation notes:**
- Phase name: the literal `build:docs` (t3 adds it to `runs.BUILD_MARKERS`; no import, so this task stands alone).
- `runs_bench`: after the run, find the `build:docs` phases of the child build records (`_children(rid)`), take each window, sum `runs_usage.for_run({**active, "started_at": a}, ended_at=b)` tokens and cost; `share` against the run's total; add `docs_step` to the `benchmark` fields and print the Contract's line. Check that `result()` for `build` accepts the extra commits of the step (README, `docs/api.md`).
- `journey_measure`: `--docs-correct yes|no`; windows from the build records in `records` (their `build:docs` phases), tokens via the existing `tokens(paths, a, b)`; `DOCS_KILL_SHARE = 0.05`; verdict per Contract; with `--journey` write `runs.followup(ns.journey, "docs_step", …)`; on `remove`, `gh issue list --state open --search "<title> in:title"` then `feedback.create_issue(title, body, labels)` when none exists; text output gets one `docs step:` line.

**Done when:** acceptance tests of AC-261.12 (record fields from a recorded fixture run) and AC-261.13 (keep, remove with one issue, unjudged, no duplicate issue; `gh` stubbed) pass.

## t8 — Run the benchmarks and raise the prompt baseline

**Files:** docs/rules/register.yml
**Covers:** AC-261.11, AC-261.12
**Goal:** the prompts' growth is measured and accepted through the documented path, and the docs step's cost is on
record for the verification.

**Implementation notes:**
- On a committed tree: `cplat platform runs benchmark quick-task --plugins plugins --reset-first` and `cplat platform runs benchmark build --plugins plugins --reset-first` (spec 900 adds `GET /todos/count`, so the detector answers `needed` on the service-python sample and the step runs).
- Then `cplat platform rules rebaseline --reason "spec 261 adds six Sonnet docs-writer agents, the build docs step reference and reviewer docs mode; quick-task and build benchmarks pass"`; commit `docs/rules/register.yml`.
- Put the build benchmark's `docs step:` line (tokens, share, duration) in the commit body, so that the reviewer can name both numbers in `verification.md` (AC-261.12).
- A failing gate or a docs share that pushes `build` past 1.5× the base median → stop and report; do not raise by hand.

**Done when:** `cplat platform rules check` passes in full; the build benchmark record holds `docs_step.ran: true` with tokens and share; the register has the new `history` entry with both run ids.
