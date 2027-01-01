# User journey: from empty folder to a running SaaS system

This walk-through is for newcomers who want to see the whole platform once. It builds one made-up [system](GLOSSARY.md#system), **Taskboard**: a Python [API](GLOSSARY.md#api) and a Next.js frontend, deployed by ArgoCD.

Every command below exists, and the reference docs are linked at the end.

**You type slash commands in Claude Code. Claude does the engineering; you review pull requests.**

---

## The mental model

Every repository has a [shape](GLOSSARY.md#shape) that decides its template and its agents; the [shapes](https://ika100.github.io/sdlc-foundry/concepts/shapes/) page lists them. The nouns behind the platform are [component](GLOSSARY.md#component), [resource](GLOSSARY.md#resource), [environment](GLOSSARY.md#environment) and [instance](GLOSSARY.md#instance), explained in the [domain model](https://ika100.github.io/sdlc-foundry/concepts/domain-model/). Two rules carry everything here:

1. **`devbox run <recipe>` is the only way anything runs**, so humans, CI and agents behave identically.
2. **[Specs](GLOSSARY.md#spec) drive the work.** A feature starts as a spec with numbered acceptance criteria you approve. The build writes failing tests first, then the code. Small changes and bug fixes skip the spec.

---

## Chapter 0 — One-time setup (10 minutes)

The [quickstart](QUICKSTART.md) has the prerequisites and the install with a check per step. In short:

| Need | How |
|---|---|
| Claude Code, `git`, `uv`, Docker | already installed; Docker only for images and the local cluster |
| devbox | `curl -fsSL https://get.jetify.com/devbox/install.sh \| bash` |
| GitHub CLI, logged in | `gh auth login` (without it, `/component:new` prints the GitHub commands instead of running them) |
| A Kubernetes cluster | `devbox run cluster-up` in the GitOps repo creates a local one (chapter 1); a real cluster is bootstrapped once by a human |

Install the starter plugins once per machine, then restart Claude Code:

```text
/plugin marketplace add ika100/sdlc-foundry
/plugin install starter@sdlc-foundry
```

`starter` installs <!-- generated: starter -->`shared`, `system`, `component` and `platform`<!-- /generated: starter -->; each plugin can be installed alone (for example `component`, which brings `shared`); plugins bring their dependencies from Claude Code 2.1.311 (`claude update`).

Every generated repo enables the other plugins it needs in its own `.claude/settings.json`.

---

## Chapter 1 — Create the system's GitOps repo

**Say:** "Create a system named taskboard with a Python API and a Next.js web UI from taskboard.yml"

```
/system:new taskboard.yml
```

`taskboard.yml` is a small manifest: `system: taskboard`, `owner: <you>`, and `components:` with `name`, `description`, `type`, `lang`. The command creates the [system repo](GLOSSARY.md#system-repo) and every component repo (chapter 2) in one go. Chapters 1 to 3 show what each step does.

What happens (no questions asked beyond the name and a description):

1. The `system` template is rendered, committed, and pushed to a new **private** repo `<you>/taskboard-gitops`.
2. You get `applications/taskboard/`. It holds:
   - a `system.yaml`, the one file you edit: environments with hosts and policy, components, APIs, resources;
   - generated ApplicationSets (dev/staging/prod);
   - a `bootstrap/` root Argo Application;
   - CI that validates everything offline: `kustomize build`, `kubeconform` incl. the Argo and Gateway CRDs, label check, secret scan.

   **This repo will own every Kubernetes manifest of the system** — the services only ship images.
3. It is *not* tagged `deployable-service` (it is the GitOps source, not a service).

> **One command for the whole system.** `/system:new` creates the GitOps repo and every component in the right order and opens one pull request that adds the components to `system.yaml`. Add `--dry-run` to preview; after a failure, `--resume` continues.

Open it: `cd taskboard-gitops && claude`. Its `CLAUDE.md` already explains the layout and pin policy to Claude.

> **One-time [cluster](GLOSSARY.md#cluster) step (human, once per cluster).** Make sure Argo can read your GitHub repos (repo credentials), then run `KUBE_CONTEXT=<your-cluster> devbox run bootstrap` in `taskboard-gitops` (it applies `bootstrap/taskboard-root.yaml`). That root Application watches `applications/taskboard/applicationset.yaml` in git — from then on every change reaches the cluster through merged pull requests, and agents never run `kubectl apply`.

> **Just want to try it on your laptop?** `devbox run cluster-up` creates a local k3d cluster (`taskboard-local`) and installs ArgoCD and the Gateway API (Traefik). It gives Argo your `gh` token for this private repo and the cluster a GHCR pull secret. It then applies the root Application and prints the URLs of exposed services. `devbox run cluster-down` removes it. Needs Docker running.

---

## Chapter 2 — Create the services

**Say:** "Add a Python API taskboard-api and a Next.js website taskboard-web to the system"

```
/component:new taskboard-api Task CRUD API --system <you>/taskboard-gitops
/component:new taskboard-web Taskboard frontend --type website --system <you>/taskboard-gitops
```

Each command: renders the template → commits → creates a private repo → adds the `deployable-service` topic → writes `.platform-app.yml` (so `/instance:promote` can later find `taskboard-gitops` from inside this repo).

| Repo | Type / language | What you get on day one |
|---|---|---|
| `taskboard-api` | `service` / `python` | FastAPI app with `/health` + `/ready`, pytest + coverage gate, ruff/mypy, Dockerfile (numeric non-root user), CI incl. multi-arch image push. **No Kubernetes files.** |
| `taskboard-web` | `website` / `typescript` | Next.js App Router, Vitest, `/api/health` `/api/ready` `/api/metrics`, Dockerfile, CI incl. multi-arch image push. **No Kubernetes files.** |

Want Java or Go instead? `--lang java` / `--lang go`. A shared library? `--type library`.

<!-- sample: manual: needs the repository created in this chapter, devbox and network access -->
```bash
cd taskboard-api && devbox shell
devbox run quality && devbox run test      # sanity check — should be green out of the box
```

---

## Chapter 3 — Build a feature from a spec

You can start immediately after Chapter 1. The feature branch is cut from the bootstrap commit, so the first pipeline run on `main` does not need to finish before work begins. Its only job is to publish the first image, which you need again only when you deploy.

In `taskboard-api`, inside Claude Code:

**Say:** "I want a ping endpoint. Write the spec, plan it and build it"

```
/component:spec "ping endpoint"     # docs/specs/001-ping-endpoint/spec.md; asks you its open questions, then whether to approve
/component:plan 001                 # design.md + plan.md for the approved spec; review the plan
/component:build 001                # tests first, then the code, verified against the spec, then a PR
```

**The spec** (`/component:spec`) is the contract: the product-manager writes the problem, stories, **acceptance criteria** with ids (`AC-001.1` … in Given / when / then), non-goals and open questions. It never guesses a decision that is yours: the command asks you each open question (with a suggested answer) and folds your answers in. A spec is built only after you approve it (`/component:spec approve 001`, or "Approve" when the command asks). Changing it later: `/component:spec --amend 001 "<change>"`.

**The plan** (`/component:plan`): the architect writes two files. The file `design.md` holds the decisions and the API contract. The file `plan.md` holds the tasks with files, dependencies and the criteria each task `covers`. The check `cplat spec check` rejects a plan that leaves a criterion uncovered or lets two parallel tasks touch the same file. It rejects the plan again if the spec's criteria change afterwards.

What `/component:build` does (you watch phase headers; it pushes the feature branch and opens the PR without asking):

| Phase | Who | Output |
|---|---|---|
| 0 | orchestrator | detects shape, switches to `feature/<spec_id>`, refuses a dirty tree or an unapproved spec |
| 1 | shape's **tester**, acceptance mode | one or more tests per criterion, named after it (`# AC-001.1`), committed while they **fail** |
| 2 | shape's **coder** agents, in parallel git worktrees | implementation until those tests pass, merged with a quality gate between merges; tasks are marked done, so a re-run resumes |
| 3 | `devbox run ci` once (the CI gates); an agent only for a red gate | lint/types → quality, tests → the coder of the task, security → dependency patch, then the security agent; the tester adds unit tests for new internals |
| 4 | **reviewer** | every criterion checked against tests and code → `verification.md` (met / not met, with evidence) |
| 4 | **docs-writer**, in a service or website whose spec changes what a consumer sees | the docs blocks of `README.md` and, in a service, `docs/api.md`; `docs: none` in `.platform-settings.yml` turns it off |
| 5 | deployment | container image verified (`devbox run image-build`, smoke start) — never Kubernetes manifests |
| 6–7 | orchestrator | spec marked done, feature branch pushed, PR opened listing every criterion, linked issues, checklist |

`/component:spec` shows every spec with its status and the next command. You review and merge the PR. CI re-runs the same recipes and, on merge to `main`, **pushes a multi-arch image** (`latest`, `sha-<7>`).

Smaller jobs need no spec: `/component:fix "description or stack trace"` (coder → quality → tester). It stops and point to `/component:spec --amend` when the change would contradict a criterion. Any time: `/component:check` (read-only audit).

Same commands in `taskboard-web`: the orchestrator detects the `website` type and uses the web coder/tester (Vitest, App Router idioms) instead.

---

## Chapter 4 — Put the components into the system

Both services have merged to `main` and their images exist. In `taskboard-gitops`:

**Say:** "Add taskboard-api and taskboard-web to the system"

```
/component:add taskboard-api taskboard-web
```

The script does five things:

1. It verifies each repo exists and has the `deployable-service` topic.
2. It reads the type, language and port from the component's `.copier-answers.yml`.
3. It writes a **complete, explicit** entry per component into `components:` of `system.yaml`: type, lang, port, probes, numeric user, writable volumes, env, replicas, resources (the shape's defaults).
4. It regenerates ApplicationSets and manifests (`devbox run render`).
5. It opens **one PR**.

New components start with a **dev instance only**.

Wiring and exposure are decided here, in the system repo — not in the components:

**Say:** "Add the API, add the web UI exposed with the API address, and set a feature flag on the web UI"

```
/component:add taskboard-api
/component:add taskboard-web --expose --env API_URL=http://taskboard-api
/component:set taskboard-web --env FEATURE_X=on     # later: change a component that is already added
```

`--expose` publishes `taskboard-web` through the Gateway. After the PR merges, `http://taskboard-web.taskboard-dev.localhost:8088/` serves the UI. That is the local cluster's port, or the next free one that `cluster-up` prints; `*.localhost` needs no DNS setup.

Edit `replicas`, `resources` or `secretRefs` of a component in `system.yaml` any time and run `devbox run render` (or ask Claude). Merge the PR; Argo creates the Applications. **dev** follows each service's `main`. Every merge opens a pin PR to its `sha-<40>` in this repo that merges itself after CI ([ADR-027](adr/027-dev-follows-main-through-pin-prs.md)). Set the `GITOPS_TOKEN` secret that `/component:new` names.

---

## Chapter 5 — Promote through the environments

**Say:** "Promote the API and the web UI to staging"

```
/instance:promote taskboard-api taskboard-web --to staging
```

One PR adds a **staging** instance to both components and pins each to the `sha-<40>` image built from its `main`. The script checks that the image exists in GHCR first, so a promotion can never point at a build that CI has not finished. Merge, and Argo creates and rolls staging.

After the first promotion, staging follows dev by itself. When a build passes its smoke tests in dev, `/component:ship` has the system repo's `pin-staging` workflow open a PR. That PR merges itself once CI passes ([ADR-041](adr/041-staging-follows-green-dev-smoke.md)), and then staging is smoked. Turn it off with `promote: manual` on the `staging` environment in `system.yaml`, or on one component's `staging` instance.

For **prod** you pin a release. In each service repo run `/component:release`. It takes the commit staging runs through these steps:

1. Quality gate, test gate, security gate.
2. Tag `vX.Y.Z` on that commit.
3. CI re-tags its image with the semver tags.
4. A follow-up PR with the changelog and the next development version.

Then:

**Say:** "Promote the API to prod, and the web UI to prod at version 1.2.0"

```
/instance:promote taskboard-api --to prod            # newest release that has a published image
/instance:promote taskboard-web --to prod --version v1.2.0     # or an explicit version
```

Prod pins the release image `1.2.0` (the `v1.2.0` git tag without the `v`, exactly what CI publishes). The command prints **ABOUT TO PROMOTE TO PRODUCTION** and waits for a yes before opening the PR. The summary of what the release has been through (smoke in dev and staging, open issues) is shown first. A prod PR never merges itself; rolling back is reverting the promote PR.

---

## Chapter 6 — A feature that spans repos

"Add billing" touches the API, the web app, maybe a shared models library. In `taskboard-gitops`:

**Say:** "Add billing with Stripe checkout: write the spec for the whole system, plan it across the repos and ship it"

```
/system:spec "add billing with Stripe checkout"   # system spec: criteria across the system; answer, approve
/system:plan 003                                  # which repo implements which criterion, in which order, the contract
/system:ship 003                                  # every ready repo in parallel, merged on green CI, until dev runs it
```

`/system:spec` writes one **[system spec](GLOSSARY.md#system-spec)** in `docs/specs/`. Its criteria are what users of the system observe. The command asks you its open questions and for approval.

`/system:plan` has the planner do three things:

- assign **every criterion to a repo**; `plan-check` refuses a plan that leaves one out;
- order the repos by real dependencies (library → API); an API and the web app that calls it run in parallel when the plan's `## Contract` section fixes the interface;
- plan the version pins.

Some features need wiring in this repo, such as a resource, exposure or an env variable. The plan lists it as `gitops:` operations on the `taskboard-gitops` entry. `/system:ship` applies them here with `cplat resource add` and `cplat component set` and opens that PR first, marked **merge first**.

`/system:ship` then starts one agent per ready repo **in parallel**. Each runs `/component:spec --from-plan` in its repo. The platform writes the repo's own spec with the system criteria it owns and the contract. The product-manager turns them into the repo's criteria. The normal Chapter 3 pipeline (`/component:plan`, `/component:build`) then runs to a PR, which merges on green checks. With `--until repos` the run stops at the open PRs.

Questions a repo spec raises come back to you. The run moves on level by level until dev runs every build. Going further is your decision, with `/instance:promote`. By hand, the same per repo: `cd ../taskboard-api && /component:spec --from-plan <plan> taskboard-api`, then `/component:plan` and `/component:build`. `/system:spec` shows the progress.

---

## Chapter 7 — Secrets, a database, telemetry and guard rails

Everything here is a declaration in the GitOps repo; `render.py` turns it into manifests and ArgoCD syncs them.

| You want | Run | You get |
|---|---|---|
| A random credential the system owns | `/component:add taskboard-api --generate taskboard-api-auth=JWT_KEY` | The platform's credentials Job creates the value in the cluster, once per environment; deleting the Secret makes a new value on the next sync. Nothing in git |
| A credential someone else issues | `/component:add taskboard-api --secret taskboard-api-stripe=STRIPE_KEY`, then `/instance:secret set taskboard-api/dev taskboard-api-stripe STRIPE_KEY` | The value is read from your secret store (locally the `secrets-store` namespace) |
| A database | `/resource:add <name>` (a named resource of `type: database`, `--external` for one outside the cluster), then `uses: [<name>]` on the component (`/component:set <component> --uses <name>`) | A CloudNativePG cluster per environment, or an ExternalSecret for an external one; `DATABASE_URL` and `PG*` reach the component (prefixed with the resource name when it uses two databases) |
| A bucket | `/resource:add <name> --type bucket [--storage <size>] [--versioning]` (`--external` for one outside the cluster), then `uses: [<name>]` on the component | A SeaweedFS store per bucket instance, or an ExternalSecret for an external one; `S3_*` and `AWS_*` variables reach the component (prefixed with the resource name when it uses two buckets, e.g. `UPLOADS_S3_BUCKET`); removing the resource keeps the data |
| A cache | `/resource:add <name> --type cache` (`--external` for one outside the cluster), then `uses: [<name>]` on the component; set `memory`, `maxmemoryPolicy`, `persistence` and `storage` in `system.yaml` | One Valkey server per cache instance (Redis protocol), or an ExternalSecret for an external one; `REDIS_URL`, `REDIS_HOST`, `REDIS_PORT` and `REDIS_PASSWORD` reach the component (prefixed with the resource name when it uses two caches, e.g. `SESSIONS_REDIS_URL`); cache data is not backed up |
| Events between components | `/resource:add <name> --type broker`, then declare an events API (`apis.<api>: {type: events}`, with `broker: <name>` when the system has several brokers) and list it in `provides` and `consumes`; no `uses` is needed | One NATS server with JetStream per broker instance (NACK creates a stream per events API and a durable consumer per consuming component), or an ExternalSecret for an external one; `NATS_URL`, `NATS_USER`, `NATS_PASSWORD`, `NATS_INBOX_PREFIX` and `EVENTS_<API>_STREAM`, `_SUBJECT_PREFIX`, `_CONSUMER` reach the provider and the consumers; streams and consumers are never deleted by the platform |
| Scale an instance on load or on a queue | Set `scale: {min: <n>, max: <n>, on: {...}}` on a component or an instance in `system.yaml`, with one trigger: `cpu`, `memory`, `consumes` (an events API and a `lag`) or `cache` (a list and a `length`); `scale` replaces `replicas` | A HorizontalPodAutoscaler for `cpu` and `memory`, a KEDA `ScaledObject` for a queue (KEDA is installed per cluster; a queue trigger may scale to zero); `/system:status` shows the replica count and its bounds |
| Upgrade a database or a cache | `/resource:upgrade <name> --to <major>` for dev, then `--env staging` (by itself with `promote: after-dev-smoke`) and by hand `--env prod`; a database needs a backup from the last 60 minutes (`/resource:backup`) | One pull request per environment, verified before the next one follows; a failed step is undone with `/resource:restore`: [UPGRADES.md](UPGRADES.md) |
| Traces and metrics | `/system:set --env <env> --observability lgtm` (sets `observability: {ui: lgtm}` on the environment in `system.yaml`) | An OpenTelemetry collector in that environment, `OTEL_*` in every component, a local Grafana at `http://grafana.localhost:8088 (or the port cluster-up prints)` |
| Policy | set `policy: audit` or `policy: enforce` on an environment in `system.yaml` | Kyverno policies for that environment (audit reports, enforce blocks) and an offline check in `devbox run validate` |

The cluster repo installs the operators these declarations need: `devbox run cluster-up` there does it locally, and on a real cluster apply it once with `devbox run bootstrap` ([ADR-162](adr/162-cluster-repo-owns-operators.md)). Back up a database or an environment with `backup` in `system.yaml` and restore with `/resource:restore` and `/system:restore`: [BACKUP-AND-RESTORE.md](BACKUP-AND-RESTORE.md). Limits: the database resource has no pooling, observability ships no alert rules. Concept pages on the documentation site: [resources](https://ika100.github.io/sdlc-foundry/concepts/addons/), [secrets](https://ika100.github.io/sdlc-foundry/concepts/secrets/), [guard rails](https://ika100.github.io/sdlc-foundry/concepts/guard-rails/).

---

## Chapter 8 — Living with it

| Situation | What to do |
|---|---|
| Agents or commands improved | `/plugin marketplace update` |
| CI / Dockerfile / devbox recipes improved in the template | `/platform:update` in each repo → review branch → PR |
| Need a feature flag in the template (e.g. migrations, observability) | `/platform:update --data needs_migrations=true` |
| New backend language/framework | `docs/templates.md` — add a shape; CI enforces the checklist |
| Repo existed before the platform | `docs/ADOPTING.md` (migration guides per shape) |
| Something broke in a recipe | fix `devbox.json` — never bypass it with raw `pnpm`/`mvn`/`go`/`uv` |
| Setup looks wrong | `/platform:doctor` (tools, `gh` scopes, Docker, kube context, plugin versions) and `/system:status` (what runs where) |
| A platform template, script or command misbehaves | `/issue:report` drafts a GitHub issue with diagnostics and secrets removed; it is filed only after you approve it (issues are public) |

---

## The whole journey in one screen

**Say, step by step:**

| You say | Claude runs |
|---|---|
| "Create a system named taskboard with a Python API and a Next.js web UI from taskboard.yml" | `/system:new taskboard.yml` |
| "Add a Python API and a Next.js website to the system" (or let `/system:new` do it) | `/component:new` |
| "I want a first feature in each service: spec, plan, build" | `/component:spec` → `/component:plan 001` → `/component:build 001` |
| "Add both components to the system" | `/component:add taskboard-api taskboard-web` |
| "Promote both to staging" | `/instance:promote taskboard-api taskboard-web --to staging` |
| "Release the API and the web UI" | `/system:release` in the gitops repo (releases every component in parallel) |
| "Promote both to prod" | `/instance:promote taskboard-api taskboard-web --to prod` |
| "Add billing to the system" | `/system:spec "add billing"` → `/system:plan` → `/system:ship` |

**As commands:**

```
/system:new taskboard.yml     GitOps repo for Taskboard plus its components
/component:new taskboard-api  Task API --system me/taskboard-gitops      (or let /system:new do it)
/component:new taskboard-web  Frontend --type website --system me/taskboard-gitops

(in each service)   /component:spec "first feature" → answer, approve → /component:plan 001 → /component:build 001  → PR → merge → image pushed
(in taskboard-gitops)      /component:add taskboard-api taskboard-web
                    /instance:promote taskboard-api taskboard-web --to staging
(in taskboard-gitops)      /system:release                       → vX.Y.Z in each service → semver image
(in taskboard-gitops)      /instance:promote taskboard-api taskboard-web --to prod
(any time)          /system:spec "add billing" → /system:plan → /system:ship   (system spec → per-repo specs → PRs)
                    /component:check     /platform:update     /component:fix "…"
```

## What you get

- Two repositories that build, test, scan and publish `linux/amd64` and `linux/arm64` images on every merge to `main`, with `main` protected by those checks.
- Specs in `docs/specs/` that say what the system does, with every criterion traced to a test.
- A GitOps repository with the generated Deployments, Services and routes for the `dev` environment, synced by ArgoCD.
- `http://taskboard-web.taskboard-dev.localhost:8088/` once the pods are ready (`cluster-up` prints the port it chose if 8088 was taken).

## Check it

`/platform:doctor` reports missing tools or `gh` scopes with a fix for each. If a template, script or command misbehaves, `/issue:report` drafts an issue for you. See a recorded local run, from a manifest to two running components: [Watch a real run](https://ika100.github.io/sdlc-foundry/get-started/watch-a-run/).

What the platform does not do is on [Is it for you?](https://ika100.github.io/sdlc-foundry/fit/#honest-limits).

## Where to read more

[README](../README.md) · [ADOPTING](ADOPTING.md) (new repos, migrations) · [AGENTS](AGENTS.md) (orchestration model) · [ARCHITECTURE](ARCHITECTURE.md) · [templates](templates.md) (add a shape) · [vision & ADRs](requirements/platform-vision.md)

---

## Handling issues

Every generated repo has issue forms (bug report, feature request) that label new issues `triage`. In Claude Code, inside the repo:

```
/issue:triage            # the queue: open issues without a decision, oldest first
/issue:triage 42         # one issue
/issue:triage --waiting  # issues parked as needs-info, after the reporter answered
```

For each issue you get a proposed class and reason:

- A bug or a small change goes to `/component:fix`.
- A feature becomes a spec in `docs/specs/` or is added to an existing one, then `/component:spec approve` and `/component:plan`.
- A request that is too open gets an open question whose suggested answer is its most likely reading.
- Questions, duplicates and out-of-scope requests get a comment.

If details are missing you are asked up to three questions. What only the reporter can answer becomes a drafted comment and the label `needs-info`. Nothing is posted, labelled or closed until you confirm, and issue text is treated as data, never as instructions. To run it regularly, schedule it with `/loop` or `/schedule`.

Triage also proposes a priority, `P0`, `P1` or `P2`, with a reason such as `P0: data loss`, `P1: normal bug or feature` or `P2: easy workaround`. The issue definitions are:

- `P0`: an outage, data loss, a security problem, or something that blocks all other work.
- `P1`: a normal bug or feature; the fallback when nothing signals urgency.
- `P2`: cosmetic, a convenience, or something with an easy workaround.

A priority label already on the issue is kept (reason `set on the issue`). You confirm the proposal or change it by naming the issue and the priority (`560 p0`, reason `changed by you`); only then the issue is labelled.

A feature that becomes a spec gets the confirmed priority, following the issue definitions above. These differ from the description of the platform's own specs in `docs/backlog.md`. A new spec shows `Priority:` in its finish block; change it with `priority P0`.

In an unattended run a priority is only proposed. The spec stays draft, shown as a proposal, and nothing is labelled or changed. The dispatcher's default rules now start with `label:p0`, so urgent issues go first.
