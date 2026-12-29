# Adopting the platform

This guide is for you if you have a working repo and want the platform's agents, commands and template updates in it, with a section for each [shape](GLOSSARY.md#shape). On 4.x already, see [Migrating from 4.x](migrating-from-4x.md); for failures, see [Troubleshooting](troubleshooting.md).

---

## New repo or new system

A new repo or [system](GLOSSARY.md#system) starts from the [Quickstart](QUICKSTART.md) (an empty folder to a shipped feature). The [user journey](USER-JOURNEY.md) takes one system from there to production, chapter by chapter: chapter 1 creates the system, chapter 2 its [components](GLOSSARY.md#component). `/component:new` lists its flags and shapes in the [commands reference](https://ika100.github.io/sdlc-foundry/reference/commands/).

---

## Existing repo (migration)

Use this path when you have a working repo and want to swap its in-tree `.claude/agents/` and `.claude/commands/` for the marketplace plugins.

### Step 1 — Add the marketplace reference

Edit `.claude/settings.json` to add the marketplace and enable the plugins:

```json
{
  "extraKnownMarketplaces": {
    "sdlc-foundry": {
      "source": { "source": "github", "repo": "ika100/sdlc-foundry", "ref": "main" }
    }
  },
  "enabledPlugins": {
    "component@sdlc-foundry": true,
    "api@sdlc-foundry": true,
    "instance@sdlc-foundry": true,
    "issue@sdlc-foundry": true,
    "platform@sdlc-foundry": true,
    "svc@sdlc-foundry": true,
    "shared@sdlc-foundry": true
  }
}
```

Keep your existing `permissions` block as-is.

### Step 2 — Remove the now-duplicate in-tree definitions

<!-- sample: manual: edits the in-tree agent definitions of an existing repo -->
```bash
git rm -r .claude/agents/ .claude/commands/ .claude/AGENTS.md
git commit -m "chore(agents): adopt sdlc-foundry marketplace, drop in-tree definitions"
```

### Step 3 — Drop the SessionStart hook from settings

The `svc` plugin ships its own SessionStart hook (`devbox run -- uv sync --all-extras`). Remove the equivalent hook from your `.claude/settings.json` to avoid duplicate runs.

### Step 4 — Smoke test

```
/component:check    # runs quality + security against your code
/component:fix      # try a trivial change to confirm the full loop works
```

Both commands route through the marketplace plugins.

### Step 5 (optional) — Adopt the template for skeleton updates

**Shortcut:** `cplat adopt --type <shape> [--data key=value]` does steps 1–5 in one commit on `chore/adopt-platform`. It:

- renders the [shape](GLOSSARY.md#shape)'s template with answers from the repo (name and org from `origin`, the description from the README);
- adds only the files the repo lacks (`CLAUDE.md`, `.claude/settings.json`, CI, `docs/specs/` …, never starter code);
- merges `devbox.json` (your recipes win) and `.gitignore`;
- keeps every other file and lists those that differ from the template;
- writes `.copier-answers.yml` and `.platform-version`.

Then make the `devbox run` recipes fit the repo and continue with `/component:spec`. `--dry-run` shows the plan. The manual way:

If you also want skeleton updates (CI workflow, devbox recipes, Dockerfile, CLAUDE.md) to flow from the platform template via `/platform:update`:

1. Pick your shape's template under `templates/` (<!-- generated: shapes -->`service-python`, `library-python`, `web-nextjs`, `system`, `cluster-gitops`, `service-java`, `service-go`, `service-typescript`, `library-typescript`, `service-dotnet`, `library-dotnet` and `library-java`<!-- /generated: shapes -->) and create `.copier-answers.yml` at the repo root recording the answers your repo *would* have given — the questions are the top-level keys of that template's `copier.yml`. For `service-python`:

   <!-- sample: illustration -->
   ```yaml
   _src_path: gh:ika100/sdlc-foundry/templates/service-python
   project_name: <your-repo-name>
   module_name: <your_python_module>
   description: <one-liner>
   github_org: <your-org>
   owner_team: <your-team>
   python_version: "3.12"
   port: 8080
   needs_migrations: <true/false>
   needs_database: <none|postgres|mysql>
   needs_observability: <true/false>
   docker_registry: ghcr.io/<your-org>
   platform_marketplace_ref: main
   ```

   Only `_src_path` (its `templates/<shape>` tail drives shape detection) and the answers matter; omitted answers take the template defaults.

2. Commit that file, then run `/platform:update`. It works on a review branch, re-applies the template, and **overwrites skeleton files** (CI workflow, Dockerfile, k8s base except `deployment.yaml`, `CLAUDE.md`, `.claude/settings.json`, lint config). It never touches project-owned files: `README.md`, `src/`, `app/`, `cmd/`, `internal/`, `tests/`, `docs/`, and `pyproject.toml`, `pom.xml`, `go.mod` or `package.json`. The report says when the template's README changed and how to see it. `devbox.json` is **merged**: the template's recipes, packages and env vars win, and the ones only your repo has are kept. The report lists what was kept, and for every template recipe it replaced, your old line.

   One exception: in a [system repo](GLOSSARY.md#system-repo), `cplat` rewrites the overview block of `README.md`, which stands between two HTML comment markers.

3. Review the diff. Skeleton files stay platform-owned, so put additions where an update cannot reach them ([ADR-031](adr/031-repo-owned-companions-for-skeleton-files.md)):

   - extra gates in the `ci-extra` recipe (`devbox run ci` and the `ci-extra` CI check run it);
   - your own recipes in `devbox.json`;
   - your own permission entries in `.claude/settings.json`;
   - extra CI jobs in a workflow file of your own;
   - project guidance and deliberate skeleton deviations in `docs/project-notes.md` (agents can write it; Claude Code protects `.claude/`, so `.claude/project-notes.md` is for notes a person writes).

   The update moves gates you had in `ci` into `ci-extra`, keeps your permission entries, and prints a `replaced …` line for every customisation it overwrote, with the place it belongs now. Commit, push, PR.

Later runs are the same: `/platform:update` (optionally `--ref <platform-tag>`).

### Tests outside `tests/`

cplat looks for tests where the repo's shape keeps them, for example `tests/**/*.py` for a Python service. `cplat spec trace`, the acceptance-test integrity check (`cplat spec test-diff`), `cplat component build tests` and the mutation check all search there. When your tests live elsewhere, for example in a uv workspace with `app/tests/` and `prototype/tests/`, list them in the committed `.platform-settings.yml`:

<!-- sample: illustration -->
```yaml
test_globs: ["app/tests/**/*.py", "prototype/tests/**/*.py"]
```

The value is a non-empty list of glob patterns relative to the repo root. It replaces the shape's globs; anything else is refused with one line. `cplat shape` prints the globs in effect as `test_globs` and their origin as `test_globs_source`.

The setting does not change what the `test` and `test-fast` recipes run: pytest takes its paths from your `pyproject.toml`. Set them there too:

<!-- sample: illustration -->
```toml
[tool.pytest.ini_options]
testpaths = ["app/tests", "prototype/tests"]
```

---

## Migrating a website repo (Next.js)

1. Enable `component`, `instance`, `svc` and `shared` in `.claude/settings.json` (marketplace reference as in Step 1), plus the `web` plugin.
2. Make the repo conform to the recipe contract: add a `devbox.json` with `install`, `dev`, `test`, `test-fast`, `lint`, `lint-fix`, `typecheck`, `quality`, `audit`, `security`, `image-build`, `image-scan`, `deploy-check` wrapping your `pnpm` scripts (`templates/web-nextjs/devbox.json.jinja` is the reference). Agents never call `pnpm`/`npx` directly.
3. App Router only: if the app still uses `pages/`, migrate or keep it out of agent-driven work (ADR-004). Pin Node and the `packageManager` field (ADR-003/005).
4. Tag the repo `deployable-service`. It needs **no** Kubernetes files: register it in the system's [system repo](GLOSSARY.md#system-repo) with `/component:add <repo> --type website --lang typescript` (use `--from-k8s` if it still has a `k8s/base`).
5. Write `.copier-answers.yml` (Step 5 above, template `templates/web-nextjs`) so shape detection does not rely on sniffing (`next.config.*` / `"next"` in `package.json`).

## Migrating a system repo

For a system's GitOps repo (Kustomize + Argo) that is not on the platform yet:

1. Enable `system`, `component`, `resource`, `instance`, `svc` and `shared`.
2. Restructure to `applications/<system>/{system.yaml,applicationset.yaml,overlays/<env>/<component>/}` (ADR-014). List every component in `system.yaml` (see [DOMAIN-MODEL.md](DOMAIN-MODEL.md#one-file-per-system)), copy `scripts/render.py` and `scripts/plan.py` plus the `devbox.json` recipes from `templates/system`, run `devbox run render`, and review that the generated overlays reproduce your current pins (render preserves existing `newTag`/`?ref=` values).
3. Write `.copier-answers.yml` with `_src_path` ending in `templates/system` (or rely on the `applications/*/applicationset.yaml` sniff).
4. Run `scripts/render.py` (via `devbox run render`) to produce `bootstrap/<system>-root.yaml`, review it, and — once per [cluster](GLOSSARY.md#cluster), as a human — `devbox run bootstrap` so Argo manages the ApplicationSets from git. If you already apply ApplicationSets by hand, delete that setup after the root Application is healthy.
5. In each component repo add `.platform-app.yml` (`gitops_apps: [<org>/<repo>]`) so `/instance:promote` works from there.

## Migrating a Java or Go repo

1. Provide the canonical devbox recipes: `lint`, `lint-fix`, `quality`, `test`, `test-fast`, `security`, `image-build`, `image-scan`. See `templates/service-java` and `templates/service-go`.
2. Enable `svc-java`, `svc-go`, `svc-ts` or `svc-dotnet`, plus `component`, `svc` and `shared`.
3. Tag the repo `deployable-service`.
4. Write `.copier-answers.yml` (Step 5).

---

## What you get after adoption

- Slash commands by noun:
  - everywhere: `/component:spec`, `/component:plan`, `/component:build`, `/component:verify`, `/component:check`, `/component:fix`, `/component:release`, `/component:ship`, `/component:new`, `/component:explore`, `/api:list`, `/instance:promote`, `/instance:secret`, `/instance:verify`, `/issue:triage`, `/issue:report`, `/platform:doctor`, `/platform:update`, `/platform:fleet`, `/platform:next`, `/platform:runs`, `/platform:retro`, `/platform:release`;
  - in system repos also `/system:new`, `/system:set`, `/system:status`, `/system:explore`, `/system:spec`, `/system:plan`, `/system:ship`, `/system:restore`, `/system:autonomy`, `/component:add`, `/component:set`, `/component:remove`, `/resource:add`, `/resource:remove`, `/resource:backup`, `/resource:restore`, `/resource:query`, `/resource:upgrade`;
  - in cluster repos `/cluster:new`, `/cluster:add`, `/cluster:remove`, `/cluster:promote`.
- Shape-specific agents (`coder`, `tester`, `deployment`, `observability`, `release`) from the plugin that owns your shape (the web plugin also has `ux-designer`, the `svc` plugin `migrations`), plus the shape-agnostic `product-manager`, `architect`, `reviewer`, `planner`, `quality`, `security`.
- For Python repos, a SessionStart hook runs `devbox run -- uv sync --all-extras` (only when `pyproject.toml` exists); the web, Java and Go plugins run their own dependency check on session start.
- One source of truth: agent updates flow via `/plugin marketplace update`, skeleton updates flow via `/platform:update`. The two channels are independent.
