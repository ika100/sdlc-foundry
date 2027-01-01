# Claude Code Multi-Agent Setup

This document describes the orchestration model used by the `svc`, `web`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet`, `shared` and `system` plugins, and by the noun plugins `component`, `api`, `resource`, `instance`, `issue`, `platform` and `cluster`, whose commands carry no agents. Read this first when adding or modifying agents.

---

## Golden rule: everything goes through `devbox run`

Every agent — human, CI, or AI — runs shell commands via `devbox run <script>`. The canonical recipes (`test`, `test-fast`, `lint`, `lint-fix`, `typecheck`, `quality`, `security`, `image-build`, `image-scan`, `deploy-check`, … — the same names in every shape, wrapping that shape's tools) are defined once in `devbox.json` and reused everywhere. Each shape's Copier template ships the full canonical set; consumer repos start with that and add project-specific recipes as needed.

If a recipe is missing, **add it to `devbox.json` and commit** — never run an ad-hoc `pip install`, `uv add`, `pnpm add`, `go get`, `mvn …`, `pytest …`, `ruff …`, or similar (one-off tool calls go through `devbox run -- <tool> …`). This keeps the dev shell, CI pipeline, and agents producing identical results.

### SessionStart hooks

The `svc`, `web`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet` and `shared` plugins ship a `hooks/hooks.json` with a `SessionStart` hook that:

- **Warns if `devbox` is missing from `PATH`** and prints the install command: `curl -fsSL https://get.jetify.com/devbox/install.sh | bash`. The hook exits 0 — it never blocks the session.
- **Runs `devbox install` (idempotent)** if a `devbox.json` is present in the working directory, so the dev environment is ready before any agent touches it. The `svc` hook additionally runs `uv sync --all-extras` for Python repos (when `pyproject.toml` exists); `web` runs `devbox run install` when `node_modules/` is missing.

A consumer repo that installs any of these plugins is therefore devbox-aware out of the box; a repo with no `devbox.json` sees the hook as a silent no-op.

### Stop hook (shared plugin)

While a `/component:ship` run is unfinished, the shared plugin's `Stop` hook keeps the session going ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)). It looks for `<git dir>/cplat-ship.json` in shell first (the worktree's own git dir, so one worktree's run never blocks a session in another, [ADR-051](adr/051-run-state-is-per-worktree.md)), so sessions without a run never start Python. With a run it calls `cplat component ship gate`, which blocks the stop with the next step, and in the build phase the untraced criteria and the red `devbox run test-fast` output. It lets the session stop when the run is done, when the orchestrator escalated (`cplat component ship escalate '<reason>'`: a merge conflict after its re-plan (or the 4th re-plan of a build), a changed acceptance test that no rule or review accepts, a security finding with no fix released or a bump that breaks a gate, a decision the spec does not answer, the user asked to stop), or after two stops without progress (recorded as the escalation). Who is held and when: the session that started or resumed the run (its owner) is held; any other session is not, and a run without an owner holds nobody and says so at each stop. Progress is a new commit on the feature branch or a phase change (for a `/system:ship` run also a repo's state change). After two stops of the owner without progress the run escalates as `no progress: 2 stops in phase <phase> without a new commit or phase change`, with the last message as an excerpt. The cause comes from a fixed rule: a matching escalation rule on the last message, else `code` when the evidence is red (untraced criteria, red tests, red required checks), else `decision`. See [ADR-070](adr/070-the-stop-hook-holds-only-the-owning-session-until-it-stops-progressing.md).

**Unit sessions ([ADR-075](adr/075-an-unattended-ship-runs-one-session-per-unit-saved-at-checkpoints.md)).** `cplat headless` runs a ship or build as one `claude -p` session per unit (`plan`, `red-tests`, `task:<id>` (one session for all tasks of a plan of at most 2 tasks or of a chain: `task:<id>,<id>`), or `batch:<id>,<id>` for up to `--parallel N` (default 3) independent `parallel_safe` tasks whose one session runs their coders at once as build Phase 2's parallel batch, `verification`, `land`) and passes `--unit <unit>` to the command, which then reads `plugins/component/references/unit-mode.md` and does only that unit. The hook also runs when `CPLAT_UNIT` is set: it holds a unit session until the unit has its checkpoint, once per `HEAD`, and a second stop without a new commit is let through and counted as a stall. Two sessions in a row without a commit on one unit escalate the run as `no progress: unit <unit> after 2 sessions without a commit`. Before the first session a preflight checks the repo allowlist, the settings rules, the git identity, `gh` login and push access, and a failure prints `preflight failed: <category>: <detail>` and escalates with cause `environment`. The sessions get a run allowlist ([ADR-076](adr/076-an-unattended-run-gets-its-permissions-per-session-from-a-checked-run-allowlist.md)): the feature branch, `commit -s`, push without force and `gh pr create`. Budgets follow the plan size and verification gets one grace ([ADR-077](adr/077-budgets-scale-with-the-plan-and-verification-gets-one-grace.md)). Details and the categories: [run-gates.md](run-gates.md#unit-sessions-and-the-run-allowlist).

---

## Permissions allowlist

Each consumer repo ships a `.claude/settings.json` (templated by Copier) with a committed allowlist that pre-approves the safe, frequent operations the pipeline needs — so `/component:build` and `/component:fix` don't pause for permission prompts mid-flight.

**Auto-allowed (in every template; the Python-only `uv`/`python` entries exist only in the Python templates, `pnpm add`/`pnpm remove` prompt in the web template):**
- Every `devbox run <recipe>` (the canonical entry point)
- Read-only git (`status`, `diff`, `log`, `show`, …)
- Local-only git writes (`add`, `commit -m`, `merge --no-ff`, `worktree add/remove`, `branch -d`, `stash`, `tag -a`)
- Read-only inspection (`ls`, `find`, `grep`, `rg`, `jq`, `cat`, `head`, `tail`, `kubectl get/describe/logs/diff`, `kubectl apply --dry-run=*`)
- Pushing to non-main feature/fix/chore/docs/refactor/release branches and version tags
- Read-only `gh` (`pr view`, `issue list`, `run view`, …) and pre-approved `gh pr merge --merge release/*`

**Always prompts (explicitly listed in `ask`):**
- Anything that touches a remote: `git push origin main`, `git pull`, `gh release *`, `docker push` (`gh pr create` is allowed: a pull request is how every change reaches `main`)
- Anything destructive: `git reset`, `git clean`, `git rebase`, `git branch -D`, `git checkout --`, `git commit --amend`
- Cluster writes: `kubectl delete`, `kubectl rollout restart/undo` (live `kubectl apply` also prompts — it's covered by default since only `--dry-run=*` is allowlisted)
- Out-of-band installs: `pip install`, `uv add`, `uv remove` (Python) / `pnpm add`, `pnpm remove` (web)

**Pre-approved by the `shared` plugin specifically:**
- `gh repo create * --private *`, `gh repo edit * --add-topic *`, `git clone --depth 1 *`, `uv run * shapes.py *` and `copier copy *` so `/component:new` and `/platform:update` can run without mid-flight prompts.

---

## How commands run the platform script

Commands never contain logic that can be code: they call `cplat <noun> <verb>` and relay its output. `cplat` is the shared plugin's `bin/cplat` launcher, on the Bash PATH while the plugin is enabled. It runs `scripts/cplat` from the installed marketplace checkout, so commands use the platform version the plugins were installed from, offline; `$CPLAT_PLATFORM` (a local checkout) and `$CPLAT_REF` (a tag) override it, and only a missing checkout makes it fetch `main`. `/platform:doctor` reports the source.

**A system ship changes each environment in one gitops PR** ([ADR-083](adr/083-a-system-ship-lands-each-environment-in-one-gitops-pr.md)). The gitops entry's `compose/<spec>` PR stays open; each component ship pushes a marker `ship/<spec>/<component>-<sha7>` when it merged (the system repo's `pin-dev` then opens no PR for that build) and ends its deploy once its image is built; the system ship pins every build on `compose/<spec>` and `cplat system ship land` merges that PR after the last component, waits for Argo CD once, runs every dev smoke and promotes staging (`promote: after-dev-smoke`) in one PR. A system repo whose `pin-dev.yml` predates 5.10 keeps one PR per component until `/platform:update`.

**A system ship's repos run in their own sessions** ([ADR-086](adr/086-a-system-ships-repos-run-in-their-own-sessions.md)). A subagent cannot start subagents, so a repo shipped by a subagent of the gitops session ran without unit mode, in one long context. `cplat system ship repo start` writes and approves the repo spec from the plan and starts `cplat headless "/component:ship <repo spec>"` in the clone as its own process, a child run of the system ship (one budget, tokens counted once); `cplat system ship next --wait` records each finished ship and starts a session that ended early once more before it escalates the repo.

**Waits are cplat commands** ([ADR-082](adr/082-a-coordinator-waits-with-a-cplat-wait-never-a-polling-loop.md)). A command that must wait runs one: `cplat pr wait` (a PR's CI), `cplat system wait --env <env> [<component>…]` (Argo CD runs `main` of the gitops repo: revision, `Synced`/`Healthy`, the pinned image), `cplat cluster wait` (the cluster repo's roots), `cplat component ship wait --repo <clone>` (a ship run reaches a phase or ends), `cplat system release wait` (the detached driver of `/system:release` releases every component in its own clone: `DONE:`, `STOPPED:`, `WAIT:`, `TIMEOUT:`), `cplat system ship next --wait` (the next action of a system ship: `start`, `wait`, `answer` for an escalated repo, `land`, `complete`, `escalate`, `done`; the system ship resumes a `decision` escalation that has a suggested answer with `cplat system ship repo resume <repo> --answer '<text>'` and holds every other with `cplat system ship repo hold <repo>`), `cplat component release wait --commit <sha>` (`main`'s `ci` run, red on image scan findings not accepted in `.trivyignore.yaml`) and `--tag vX.Y.Z` (the tag's image job). Exit 0 reached, 1 red or escalated, 2 timeout (run it again, at most twice, then escalate with cause `environment`); `--refresh` right after a merge the command made. Commands and agents never write a polling loop: a test fails on a shell loop with `sleep` on `kubectl`, `gh` or `cplat` in their files.

---

## Shapes and agent dispatch

Every `/component:*` command starts by detecting the repo's **shape** (`.copier-answers.yml`, falling back to file sniffing) and looks it up in `shapes.yml`. Coder, tester, deployment, observability and release agents are then spawned from the plugin that owns the shape (`web:coder`, `svc-java:tester`, `svc-go:release`, …; `svc:*` for Python); product-manager and architect (`svc`) and quality and security (`shared`) are shared by all shapes. system repos do not use `/component:spec`, `/component:plan` or `/component:build`; they use `/component:add|set|remove`, `/resource:add`, `/instance:promote` and `/system:spec|plan|ship` (`cplat shape` prints the routing). The multi-repo flow: `/system:spec` (system spec, approved) → `/system:plan` (criteria per repo, contract) → `/system:ship` writes each ready repo's spec from the plan and ships the repo in its own headless `/component:ship` session, independent repos at once → dev → `/instance:promote`.

---

## Parallel implementation via git worktrees

`/component:build` Phase 2 fans coder agents out in parallel using the Agent tool's `isolation: "worktree"` mode. Each parallel coder works in its own git worktree on its own branch; the orchestrator merges branches back onto the base branch sequentially with a quality gate between each merge.

Worktrees must start at the **feature branch**, where the spec, the plan and the red acceptance tests are: every template sets `worktree.baseRef: "head"` in `.claude/settings.json` (Claude Code's default branches from `main`), and each coder of a batch first resets its worktree to the feature head with `cplat component build reset`, which moves only a clean agent worktree (a blanket `git reset` rule would reach the main checkout too), because a session started outside the repo root never reads that setting (#319, #501); `cplat component build merge` refuses a task branch without the acceptance tests. Only a probe worktree that cannot be created makes the build sequential.

The flow only works when the architect's plan is machine-readable. `docs/specs/<id>/plan.md` starts with a YAML metadata block (exact format: `plugins/svc/skills/spec-format/references/plan.md`; `cplat spec check` validates it):

```yaml
---
spec_id: <NNN>-<slug>
shape: <shape-id>      # service-python | web-nextjs | service-java | service-go | service-typescript | service-dotnet | library-dotnet | …
spec_hash: <from cplat spec hash>   # the plan is invalid once the criteria change
tasks:
  - id: t1
    title: ...
    files: [<paths the task will touch>]
    covers: [AC-<NNN>.1]           # every active criterion is covered by some task
    parallel_safe: true
    depends_on: []
    # done: true                   # written by the build as tasks merge; a re-run resumes
---
```

The orchestrator:

1. **Topologically sorts** tasks by `depends_on`.
2. At each dependency level, **greedily groups `parallel_safe: true` tasks into batches** whose `files` sets are disjoint.
3. For each batch ≥ 2: spawns one coder per task **in one assistant turn** (multiple Agent tool calls in parallel), each in its own worktree. Each coder commits inside its worktree before returning, and runs only its own task's tests with `cplat quiet test-fast -- <its tests>` ([ADR-094](adr/094-a-build-runs-each-coder-on-its-own-tests-and-new-tests-under-load.md)).
4. **Merges sequentially** back onto the base branch with `cplat component build merge` (`git merge --no-ff`). After each merge: `devbox run lint-fix`, then `cplat spec test-diff --task <task>` (acceptance tests may only be reformatted, or change comments, docstrings and static imports; any other change needs a rule or an independent review), `devbox run quality` and `cplat validate run` (the checks the change can affect). A lint, type or test failure goes back to that task's coder. Each merged task is marked `done` in the plan and committed on its own (one commit per task), so the next merge starts from a clean tree.
5. Cleans up worktrees and branches as it merges.

In the platform repo `cplat component build merge` refuses a task branch with an unsigned commit (DCO), so the coder signs off with `git commit -s`. Before Phase 3 the build runs the spec's new acceptance tests three times at once (the load run, step 2.6); a failure that does not repeat goes to the tester as a harness problem.

**A merge conflict is re-planned once per task (at most 3 re-plans per build), then escalated; it is never resolved by hand.** A conflict means the architect's `files` declarations were inaccurate, so the fix is to update the plan. `cplat component build merge` aborts the merge and sets the task aside; the architect amends only `files` / `depends_on` / `parallel_safe` of tasks that are not done; the task runs again on top of the merged work. This happens without asking, attended or not.

Merge conflicts, files outside the plan and hand-backs are recorded per agent, shape and model; `cplat platform runs report --agents` shows which agent causes rework and whether a release changed it (`--by-version`).

---

## Feature branch and PR lifecycle

Both `/component:fix` and `/component:build` include:

- **Phase 0** (pre-flight): if on `main`, create `feature/<slug>` branch before any work starts.
- **Final PR phase**: after all quality/test/security gates pass, `cplat pr open` runs the checks, pushes the feature branch and opens the PR without asking. A forced push and a push to `main` stay in the `ask` permission list.

`/component:ship` goes further without asking: `cplat component ship pr` pushes only the spec's feature branch and opens the PR, `cplat component ship land` merges it after every reported check passed (never with a pending, failed or missing check), and `cplat component ship deploy` waits for the system repo's pin PR. None of it needs branch protection or auto-merge, which private repos on GitHub Free lack ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)); the system repo's `pin-dev` workflow merges pin PRs the same way.

**The one-session path** ([ADR-181](adr/181-one-session-build-trades-locked-tests-for-fault-check-and-independent-review.md)) is an option: `/component:build <n> --one-session` or `/component:ship <n> --one-session`. The command session itself writes code, tests and docs and starts no subagent; `cplat component build one-session submit` then starts a detached driver that runs the checks, a fault check and a list of changed tests and checks, and starts the reviewer as its own `claude -p` process with only Read, Glob and Grep. It stops after 3 rounds, and a ship run on this path never merges: it stops at the open PR and a person merges it, because the unattended merge rests on tests written before the code. The path is marked in git (`Build-path: one-session`), so any worktree finds it again. Neither the dispatcher nor `cplat next` adds the option. How to try it: [Build in one session](unattended-delivery.md#build-in-one-session-try-it).

### Automatic issue linking and closing

The PR phase explicitly scans for GitHub issue references — `#NNN` patterns — in:
- The task/feature description (`$ARGUMENTS`)
- Every commit message on the branch
- the spec's `tracks:` issues (`build` only)

Each candidate issue is verified via `gh issue view` to confirm it is `OPEN`. Live `Closes #NNN` lines (not HTML comments) are injected into the PR body. When the PR merges into `main`, GitHub automatically closes each linked issue.

The `/component:release` pipeline adds a second safety net: **Phase 7** scans all commits included in the release (since the previous tag) for `#NNN` references and calls `gh issue close` on any that are still open, with a comment linking to the release version.

---

## Overview

Before the spec, a person can run `/component:explore <topic | #issue>` (`/system:explore` in a system repo): an optional, read-only conversation with no agent and no unattended caller. It ends in a DECIDED block that `/component:spec` takes as the starting point; nothing is written until the spec.

```
/component:spec   ──►  product-manager  ──►  your answers to its open questions  ──►  your approval
                    │
                    ▼
               docs/specs/<NNN>-<slug>/spec.md   (criteria AC-<NNN>.<n>, non-goals)

/component:plan   ──►  [ux-designer] ──►  architect  ──►  design.md (contract) + plan.md (tasks covering every criterion; cplat spec check)
                       (website specs that change what a user sees: ux.md)

/component:build  ──►  tester (acceptance mode) ──► coders ║parallel║ ──► merge+quality ──► CI gates (agent if red)     ──► reviewer ──► deployment ──► PR
                       │                         │ (1 worktree per task)                │                              │              │
                       ▼                         ▼                                      ▼                              ▼              ▼
                failing tests per AC     code until they pass                 lint, coverage, CVEs            verification.md   Dockerfile image

/component:build <n> --one-session  (option, never the default; approved spec, no plan, no acceptance tests yet)
                  ──►  one session writes code, tests and docs ──► one-session submit (detached: checks ──► fault check ──► changed-test list ──► independent reviewer, claude -p) ──► one-session wait ──► PR (max 3 rounds; a person merges)

/component:verify ──►  cplat spec trace + reviewer (no code changes)

/component:ship   ──►  [plan] ──► [build Phases 0–6] ──► cplat component ship pr ──► cplat component ship land ──► cplat component ship deploy
                                                                         │  red: logs → coder → push │  pin PR merged,
                                                                         │  (max 3 rounds)           │  Argo healthy
                                                                         └── merge only when every check passed (no branch protection needed)
                 Interactive: `ship start --detach` hands the run to one `cplat headless` process; the session only runs `ship wait`, relays questions and prints `ship status`'s report (`--here` keeps the run in the session)
                 Stop hook: no stop until done or `cplat component ship escalate`; `cplat headless` resumes it in fresh sessions

/component:fix       ──►  coder (diagnose) ──►  coder (fix) ──►  tester (verify)
                                  └──────────── loop (max 3) ──────────────┘

/component:check ──►  quality + security (parallel, read-only)

/component:release  ──►  release target (the commit staging runs) ──►  quality ──►  tester ──►  security gate
                         ──►  tag that commit ──►  release agent: CHANGELOG + next development version (follow-up PR)

/instance:promote <component...> --to <env>   ──►  cplat instance promote  ──►  PR (Argo reconciles on merge)
/component:add|set|remove <component...>    ──►  cplat component add|set|remove  ──►  PR (system.yaml + generated ApplicationSets)
/system:spec <desc> → /system:plan <id>      ──►  product-manager ──► system:planner ──►  docs/specs/<id>/ + docs/plan/<id>.md
/system:ship <id>                        ──►  cplat system ship drive (detached, no model) starts one headless /component:ship session per ready repo; the session runs cplat system ship wait  ──►  PRs
```

---

## Agents by plugin

### `svc` plugin

| Agent | Model | Job |
|---|---|---|
| `product-manager` | opus | Specs (`docs/specs/<id>/spec.md`): stories, acceptance criteria `AC-<NNN>.<n>`, non-goals, open questions for the user; folds triaged issues into specs |
| `architect` | opus | `design.md` (decisions, contract), `plan.md` (tasks with `files`, `covers`, `parallel_safe`, `depends_on`), ADRs |
| `reviewer` | opus | Checks a build against its spec (criteria, non-goals, plan, contract); writes `verification.md`; read-only on code |
| `docs-writer` | sonnet | README docs blocks and `docs/api.md` after verification, for specs `cplat spec docs` marks `needed`; one per docs-writer shape plugin |
| `coder` | sonnet | Python implementation; done when the acceptance tests of its task pass |
| `tester` | sonnet | Acceptance tests from the spec before the code; pytest, coverage, bandit |
| `migrations` | sonnet | Alembic migrations |
| `observability` | sonnet | structlog + Prometheus + OTel scaffolding |
| `release` | sonnet | Follow-up after the tag: CHANGELOG entry and next development version in a PR; never tags |
| `deployment` | sonnet | Dockerfile and GHCR CI (image only — manifests live in the system repo, ADR-017) |

**Docs step.** After verification, `/component:build` reads `references/build-docs.md` in a repo whose shape declares `docs_writer` in `shapes.yml`. `cplat spec docs <id>` answers `needed` or `none` (the spec's `docs:` field, else its criteria); on `needed`, `cplat component build docs <id> --start` exports the OpenAPI document where `devbox.json` has an `openapi-export` recipe (the Python service template), the `docs-writer` (sonnet) writes only the README `docs:features` and `docs:usage` blocks and, in a service, `docs/api.md`, `--check` refuses any other change (one retry, then `--restore`), and the reviewer in docs mode records `## Docs` in `verification.md` (ADR-174).

**UX design step.** Between approval and the architect, `/component:plan` asks `cplat spec ux <id>`: only in a repo whose shape declares `ux_designer` in `shapes.yml` (today `web-nextjs`), and only for a spec whose criteria or stories name something a user sees (or whose front matter says `ux: needed`), it runs `web:ux-designer` (opus) once. It writes `docs/specs/<id>/ux.md` (flows, screens, states, accessibility; `cplat spec check` validates it and its `spec_hash`), the architect plans from it, the coder brief carries its `UX` field and the reviewer lists a screen or state the build lacks as a deviation. Service and library repos never route the agent.

Orchestrators dispatch `coder`, `tester`, `deployment`, `observability` and `release` to the plugin that owns the repo's shape (`<plugin>:<role>`; `cplat shape` prints the routing); for `service-python` / `library-python` that is `svc`. `product-manager`, `architect`, `reviewer`, `quality` and `security` are shape-agnostic.

The spec formats (`spec.md`, `design.md`, `plan.md`, `verification.md`, test tagging) live in one place, the `svc:spec-format` skill (`plugins/svc/skills/spec-format/`). Agents read its reference files through `${CLAUDE_PLUGIN_ROOT}` instead of restating them; testers in other plugins carry only their language's tagging idiom ([ADR-026](adr/026-feature-specs.md)).

### `web` plugin (`web-nextjs`)

| Agent | Model | Job |
|---|---|---|
| `ux-designer` | opus | `ux.md` (flows, screens, states, accessibility) before the architect, for specs that change what a user sees; a decision every later agent reads |
| `docs-writer` | sonnet | README docs blocks after verification (the docs step, ADR-174) |
| `coder` | sonnet | App Router + strict TypeScript; sonnet is enough for pattern-driven UI/route work |
| `tester` | sonnet | Vitest + Testing Library, Playwright when enabled |
| `deployment` | sonnet | Standalone-output Dockerfile and CI (image only) |
| `observability` | sonnet | `/api/metrics`, OpenTelemetry instrumentation, alerts |
| `release` | sonnet | `package.json` version (a library: none, the tag is its version), CHANGELOG, release PR |

### `svc-java` plugin (`service-java`, `library-java`)

| Agent | Model | Job |
|---|---|---|
| `docs-writer` | sonnet | README docs blocks and `docs/api.md` after verification (the docs step, ADR-174) |
| `coder` | sonnet | Spring Boot 4 / Java 21 implementation (a library: plain Java) |
| `tester` | sonnet | JUnit 5 + Spring Boot Test, JaCoCo gate |
| `deployment` | sonnet | Distroless Java image, JVM-aware probes |
| `observability` | sonnet | Actuator + Micrometer + OTel agent |
| `release` | sonnet | `pom.xml` version via `versions:set` (a library: none, the tag is its version) |

### `svc-go` plugin (`service-go`)

| Agent | Model | Job |
|---|---|---|
| `docs-writer` | sonnet | README docs blocks and `docs/api.md` after verification (the docs step, ADR-174) |
| `coder` | sonnet | Idiomatic Go (chi, slog) |
| `tester` | sonnet | stdlib `testing` + httptest, race detector |
| `deployment` | sonnet | distroless/static image, ldflags version |
| `observability` | sonnet | slog + Prometheus client_golang |
| `release` | sonnet | CHANGELOG + PR; version is the git tag |

### `svc-ts` plugin (`service-typescript`, `library-typescript`)

| Agent | Model | Job |
|---|---|---|
| `docs-writer` | sonnet | README docs blocks and `docs/api.md` after verification (the docs step, ADR-174) |
| `coder` | sonnet | Fastify + strict TypeScript, JSON-schema routes, Drizzle migrations |
| `tester` | sonnet | Vitest through `app.inject`, Testcontainers PostgreSQL, `@smoke` tests |
| `deployment` | sonnet | distroless Node image (production dependencies only) |
| `observability` | sonnet | prom-client, OpenTelemetry Node SDK, pino trace ids |
| `release` | sonnet | `package.json` version, CHANGELOG, release PR |

### `svc-dotnet` plugin (`service-dotnet`, `library-dotnet`)

| Agent | Model | Job |
|---|---|---|
| `docs-writer` | sonnet | README docs blocks and `docs/api.md` after verification (the docs step, ADR-174) |
| `coder` | sonnet | ASP.NET Core minimal APIs, C# with nullable on, `[LoggerMessage]` logging, EF Core migrations |
| `tester` | sonnet | xUnit v3 through `WebApplicationFactory`, Testcontainers PostgreSQL, smoke tests of category `smoke` |
| `deployment` | sonnet | chiseled ASP.NET Core image, numeric non-root user |
| `observability` | sonnet | prometheus-net, OpenTelemetry .NET SDK, trace ids in the JSON log lines |
| `release` | sonnet | CHANGELOG + PR; the tag is the version (the image's, or the package's for a library) |

### Noun plugins (`component`, `api`, `resource`, `instance`, `issue`, `platform`, `cluster`)

They have no agent. `/instance:promote`, `/instance:rollback`, `/component:add|set|remove`, `/resource:add|remove`, `/instance:secret`, `/instance:verify`, `/api:list` and `/platform:update` run `cplat instance promote|rollback|secret|verify`, `cplat component add|set|remove`, `cplat resource add|remove`, `cplat api list` and `cplat platform update` and relay its output; `/component:spec|plan|build|ship|verify|fix|release` dispatch the `svc` agents above.

### `system` plugin

| Agent | Model | Job |
|---|---|---|
| `system:planner` | opus | Multi-repo plan (`docs/plan/<spec_id>.md`, ADR-011, ADR-026): which repo implements which criteria, in what order, against which contract. opus because decomposition across repos is the hard judgement call |

### `shared` plugin

| Agent | Model | Job |
|---|---|---|
| `quality` | sonnet | Runs `devbox run quality` for the repo's shape (ruff + mypy, ESLint + tsc, Spotless + Checkstyle, golangci-lint, kustomize/kubeconform, …) |
| `security` | sonnet | Runs `devbox run security` (pip-audit/pnpm audit/OWASP DC/govulncheck + detect-secrets) and trivy on images |
| `diagnose` | sonnet | Read-only diagnosis of one failed `cplat` step: replies in at most 15 lines with `verdict:` (`real failure`, `false alarm`, `environment`), `fix:` and evidence; each coordinator hands it a `RED:`, `NO RUN:` or `ESCALATED:` result instead of investigating ([ADR-144](adr/144-the-coordinator-diagnoses-in-a-subagent.md)) |

---

## The dispatcher

`cplat dispatch` starts the `/component:fix` and `/component:ship` runs of a repo for you: plain code that reads `.platform/dispatch.yml`, picks the
ready issues and specs, and runs one headless session per slot in its own worktree. It calls a model only for two short read-only checks (is
the issue still true on `main`; does a spec's work split into parallel tasks) and never replaces the orchestrators described here: a unit is
the same fix or ship run you would start by hand. Every merge cplat makes holds a per-repo merge lock
([ADR-089](adr/089-every-merge-into-main-holds-the-repo-merge-lock.md)). Setup, verbs and held reasons are in the [dispatcher guide](dispatch.md).

---

## File conventions in consumer repos

| Path | Purpose |
|---|---|
| `docs/specs/<NNN>-<slug>/` | Feature specs: `spec.md`, `design.md`, `plan.md`, `verification.md` ([ADR-026](adr/026-feature-specs.md)) |
| `docs/backlog.md` | One-line index of the specs (generated table) plus your own notes |
| `docs/plan/<slug>.md` (system repo) | Multi-repo plans (ADR-011) |
| `docs/adr/<nnn>-<title>.md` | Architecture decision records |
| `docs/env-vars.md` | Required environment variables |
| `docs/security/scan-<date>.md` | Security scan reports |
| `docs/migrations/runbook.md` | Migration runbook |
| `applications/<system>/system.yaml` (system repo) | The whole system: environments, components, APIs and resources;  the manifests under `overlays/` are generated from it |
| `migrations/` | Alembic migration scripts |
| `tests/` | pytest test suite |
| `.github/workflows/` | CI/CD pipelines |
| `pyproject.toml` | Python project config |
| `.pre-commit-config.yaml` | Pre-commit hooks |
| `CHANGELOG.md` | Release changelog |

---

## Rules in prompts

Every rule in an agent or command prompt states its reason, so that an agent can tell where the reason does not apply and say so in its report instead of following the letter. Rules have a class: `hard` (departing does harm that cannot be undone or overrides the user's consent or a gate's integrity; the prompt marks the sentence `**Hard rule:**` and states the rule), `practice`, `experience` (added after an incident, with its issue as source), `not a rule` and `retired`. The register in [`docs/rules/`](rules/README.md) holds one entry per rule sentence and the list of hard rules with what enforces each. `cplat platform rules check` validates it in CI and fails when a sentence is unclassified, has no reason, a hard rule is unmarked, or the prompts grow past the recorded size, and it resolves every link, anchor, `cplat` name and slash command a prompt names and refuses an unmarked test pin of prompt wording (tests check structure; `# interface: <reason>` marks a literal code depends on); the size rises only through `cplat platform rules rebaseline`, gated on the benchmark. A rule is retired through the retro, which proposes rules to retire, and `cplat platform pr-check` gates the retirement on the benchmark. Decisions: [ADR-091](adr/091-agent-rules-carry-their-reason-in-a-checked-register.md), [ADR-103](adr/103-prompt-tests-check-structure-not-wording.md).

## Model selection convention

- `model: opus` — agents whose primary output is *decisions* downstream agents consume (`product-manager`, `architect`, `system:planner`) or that judge the result (`reviewer`). One bad plan poisons the whole run, so the reasoning headroom pays for itself.
- `model: sonnet` — execution agents (everything else).

When adding a new agent that needs to run shell commands, copy the **Shell rule** from `coder.md` or `quality.md` into the system prompt so the new agent inherits the same convention: shell only via `devbox run <script>`, recipes pinned in `devbox.json`.
