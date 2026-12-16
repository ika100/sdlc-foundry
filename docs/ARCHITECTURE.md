# Architecture

This page is for developers and platform maintainers who want to know why the platform has two distribution channels, several plugins and generated GitOps manifests.

## The problem

The ika100 fleet has many Python service repos (FastAPI-style, devbox-driven, k8s-deployed) plus one GitOps repo that wires them together via ArgoCD. The agentic Claude Code setup we built for the first service (money-maker) is ~99% generic — the 10 agents, 7 slash commands, and orchestration model would work for any repo with the same [shape](GLOSSARY.md#shape). But hand-copying them into each new repo doesn't scale:

- **Drift.** Each copy diverges from the others as agents get tweaked.
- **No central updates.** Improving the architect's plan format requires editing N repos.
- **Project-specific hardcoding.** `devbox.json`'s `--cov=<module>` and `<project>:scan` Docker tag have to be sed-replaced every time.

## The shape we chose

Two channels of distribution:

1. **Claude Code marketplace** — plugins published from this repo: one per noun (`system`, `component`, `api`, `resource`, `cluster`, `instance`, `issue`, `platform`), the shape plugins (`svc`, `web`, `svc-java`, `svc-go`, `svc-ts`, `svc-dotnet`), the common plugin, and `starter`, which installs <!-- generated: starter -->`shared`, `system`, `component` and `platform`<!-- /generated: starter --> together. `app` and `gitops` hold only tombstones of the 4.x commands. Consumers reference the marketplace in their `.claude/settings.json`; updates flow via `/plugin marketplace update`.

2. **Copier templates** — one template per shape (see `shapes.yml`) that ships the project skeleton: `devbox.json`, CI workflow, `CLAUDE.md`, Dockerfile, language manifests (no Kubernetes files: the [system repo](GLOSSARY.md#system-repo) owns them, ADR-017). Updates flow via `/platform:update`, which re-applies the template with the repo's recorded answers on a review branch.

These two channels run at different speeds — agents evolve frequently, project skeletons evolve rarely — and `/platform:update` keeps the skeleton current without touching project-owned files. Maintaining two artifacts is cheaper than maintaining one big one that conflates both.

## Shapes

The platform is multi-shape: <!-- generated: shapes -->`service-python`, `library-python`, `web-nextjs`, `system`, `cluster-gitops`, `service-java`, `service-go`, `service-typescript`, `library-typescript`, `service-dotnet`, `library-dotnet` and `library-java`<!-- /generated: shapes -->. `shapes.yml` is the registry (id → plugin, template, deployable?, detection). Commands detect a repo's shape from `.copier-answers.yml` (fallback: file sniffing, `scripts/detect-shape.sh`) and route each role to `<plugin>:<role>`; the `/component:*` and `/system:*` orchestrators, product-manager and architect stay shape-agnostic. Adding a shape is a documented checklist (`docs/templates.md`) enforced by `scripts/shapes.py check` in CI. Decisions: ADR-008 (detection), ADR-013 (plugin enablement), ADR-015 (registry).

**GitOps owns the manifests (v2).** Services ship an image; the [system](GLOSSARY.md#system)'s system repo describes how each one runs in `system.yaml` and generates Deployment/Service/HTTPRoute with `render.py`. Argo reads only that repo, wiring between [components](GLOSSARY.md#component) is system configuration, and promotion pins an image tag (ADR-017).

**Two kinds of GitOps repo.**

- A [*cluster*](GLOSSARY.md#cluster) repo (`cluster-gitops`) owns what several systems on a cluster share ([CLUSTERS.md](CLUSTERS.md)).
- A *system repo* (one per SaaS system) lists the system's components in `system.yaml`. It pins versions per [environment](GLOSSARY.md#environment): `dev` tracks main, and `/instance:promote` pins `staging` and `prod`. The ApplicationSets and overlays are generated from it (ADR-006/014).

`/system:spec`, `/system:plan` and `/system:ship` take a feature across a system's repos. There is one [system spec](GLOSSARY.md#system-spec), its criteria are assigned per repo, and each repo is built from its own slice (ADR-011/023/026).

## Why not GitHub Templates

GitHub Templates fork once and then drift forever. Copier re-applies a template to an existing repo from recorded answers and skips project-owned files (`_skip_if_exists`). So improvements to the CI workflow or devbox recipes flow into existing repos without re-cloning.

Copier's own 3-way `copier update` is not usable here. It needs the template's git history, and our templates live in subdirectories of this repo. Hence `/platform:update`.

## Why several plugins, not one

Different repo roles need different agents:

- A Python service needs `coder` / `tester` / `migrations` / `deployment` (the `svc` plugin).
- The GitOps repo needs the `planner` of the `system` plugin and no `coder`: `cplat` renders and promotes.
- A library needs `coder` / `tester` but no `deployment`.

Single-plugin would force every consumer to load every agent. The split lets each repo enable only what it uses (`svc` is enabled in every repo, because it owns the shape-agnostic product-manager, architect and reviewer).

`shared` exists because `quality` and `security` are needed by every repo. Pulling them into a shared plugin avoids one definition per shape drifting apart.

## Why ArgoCD ApplicationSet

The standard alternative — manually registering each new service in the GitOps repo by editing a list of Applications — is friction that scales linearly with services. In a system repo, `render.py` generates the `ApplicationSet`s and the root Application from `system.yaml`. The ApplicationSets are list generators with one element per component. So a new component is one `/component:add` pull request and nobody edits an Application by hand.

The contract enforced by this convention:

- Service repos opt in via the GitHub topic `deployable-service` (`/component:new` sets it; `/component:add` refuses a repo without it).
- Every manifest is generated from the component's entry in `system.yaml`; the component repo ships only an image (ADR-017).

Promotion to production (staging → prod) is the one explicit, human-approved step — `/instance:promote` pins an image tag in the target overlay, shows an evidence summary and opens a PR. Staging follows a green dev smoke by itself through the system repo's self-merging `pin-staging` PR ([ADR-041](adr/041-staging-follows-green-dev-smoke.md); `promotion: {staging: manual}` switches it off). Argo reconciles after merge.

## What this is NOT

- It is **not** a service catalog or developer portal (Backstage territory). We don't need an internal UI yet — at the current scale, slash commands and a marketplace cover developer experience well enough.
- It is **not** opinionated about cloud or k8s flavor — manifests are pure Kustomize, the ApplicationSets are generated by `render.py` from `system.yaml`; Flux would need a different generator.
- It is **not** a vendor of agents. Agents and templates are deliberately thin wrappers around devbox, gh, kubectl, and copier. We add intelligence (when to fan coders out, how to gate quality) but not new tooling.

## When this stops being the right shape

If the fleet grows past ~15–20 services with a dedicated platform team, the next step is Backstage-style scaffolder + service catalog. Until then, the marketplace + Copier combo is the sweet spot.
