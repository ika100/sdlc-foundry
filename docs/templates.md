# Adding a new shape (template authoring guide)

This guide is for maintainers who add a new backend or frontend stack to the platform. It lists everything one pull request must deliver.

A **[shape](GLOSSARY.md#shape)** is a kind of repo the platform can bootstrap and operate. The shapes of this platform release:

<!-- generated: shapes -->
| Shape | What it is | Deployable | Status |
|---|---|---|---|
| `service-python` | python / fastapi | yes | stable |
| `library-python` | python | no | stable |
| `web-nextjs` | typescript / nextjs-app-router | yes | stable |
| `system` | gitops | no | stable |
| `cluster-gitops` | gitops | no | stable |
| `service-java` | java / spring-boot-3 | yes | stable |
| `service-go` | go | yes | stable |
| `service-typescript` | typescript / fastify | yes | stable |
| `library-typescript` | typescript | no | stable |
| `service-dotnet` | csharp / aspnetcore-minimal-api | yes | stable |
| `library-dotnet` | csharp | no | stable |
| `library-java` | java | no | stable |
<!-- /generated: shapes -->

The plugin of a shape is its `plugin:` in `shapes.yml`:

- `svc-ts` for the TypeScript services and libraries;
- `svc-dotnet` for the .NET ones;
- `svc-java` for the Java ones;
- `svc-go` for `service-go`;
- `svc` for the Python shapes;
- `web` for `web-nextjs`;
- `system` for `system`;
- `cluster` for `cluster-gitops`.

This guide is the contract from [platform-vision §4.1](requirements/platform-vision.md) made concrete. `service-go` and `service-java` are the worked examples, so copy their layout. `web-nextjs` shows a non-Python JS stack. The command `uv run scripts/shapes.py check` (run in CI) enforces everything marked **[checked]** below.

Deliver all of it in one PR.

## 1. Registry entry — `shapes.yml` [checked]

- **Library shapes** need a `publish:` block with `registry` (`github-release`, `github-npm`, `github-maven` or `github-nuget`). The template publishes only from its release tag. It needs a `publish` recipe (`publish vX.Y.Z [--dry-run]`). It also needs a `publish` CI job that needs `main-ci` (main's green ci run of the tagged commit, #1375) and holds the workflow's only write permission ([ADR-125](adr/125-library-releases-publish-to-github-on-the-tag.md)) **[checked]**.
- **Library publishing off github.com.** The GitHub Packages publish needs github.com, or GitHub Enterprise Server with the Maven registry. A `library-java` repo on Enterprise Server deploys to `<host>/_registry/maven`. GitHub Enterprise Cloud with data residency (`*.ghe.com`) has no Maven registry, so a repo there attaches its jars to the tag's GitHub release. The template takes the host from the answer `github_host` (ADR-125, Note). The TypeScript and .NET library templates publish from github.com only.
- **Deployable shapes** also need a `runtime:` block (port, probes, numeric `user`, `volumes`, `env`, `resources`). `/component:add` copies it into the [component](GLOSSARY.md#component)'s entry in `system.yaml` (ADR-017). 
- **Every shape:** add it (see [ADR-015](adr/015-shape-registry-as-code.md) for every field). Start with `status: planned` while the template is incomplete. Switch to `stable` in the same PR that makes the check pass.
- `deployable: true` means `/component:new` adds the `deployable-service` topic.
- Add a row to the PRD §4 table. The check compares shape id, plugin and template.

## 2. Copier template — `templates/<id>/`

Required files [checked unless noted]:

| File | Notes |
|---|---|
| `copier.yml` | `_templates_suffix: .jinja` (see below), `_answers_file: .copier-answers.yml`, `_skip_if_exists` for project-owned files, `_tasks` for bootstrap (they are skipped in CI with `--skip-tasks`, so the rendered tree must already be valid) |
| `{{ _copier_conf.answers_file }}.jinja` | Copier's answers file — **load-bearing**: shape detection reads `_src_path` from it |
| `devbox.json[.jinja]` | The canonical recipes: `lint`, `lint-fix`, `quality`, `test`, `test-fast`, `security`; deployable shapes also `image-build`, `image-scan`, `deploy-check` (plus `dev`, `deploy`, `typecheck`, `audit`, `secrets-scan` by convention). Recipes wrap the language tools — agents never call them directly |
| `devbox.lock` | Generated from the default render by the weekly pin update (section 6), never edited by hand: it names the nixpkgs commit of every package in `devbox.json`, so a new repo installs the tools the release was tested with. An answer that changes a package resolves only that package. `/platform:update` never replaces a repo's own lock with this file **[checked]** (the `template-install` workflow, section 6) |
| `scripts/gate.sh` | **A gate that checked nothing fails** ([ADR-074](adr/074-a-gate-that-checked-nothing-fails.md)): the covered gates (`test`, `test-fast`, `validate`, `render-check`, `secrets-scan`) call this helper, which prints `<gate>: checked nothing: <what was empty> - <how to fix>` and exits non-zero on a count of 0. It is one byte-identical file per template, copied by `scripts/sync-template-copies.py`. A new template needs an entry in the coverage table of `tests/cplat/test_130_empty_gates.py` or the suite fails; a new gate recipe calls `scripts/gate.sh` too |
| `.trivyignore.yaml`, `scripts/accepted-cves.sh`, `scripts/audit-accepted.sh` | All ten dependency shapes: the repo-owned list of reviewed, accepted vulnerabilities in Trivy's YAML ignore format (each entry an id, a `statement` and an `expired_at` at most 30 days ahead; in `_skip_if_exists`), read by `devbox run audit` (through `scripts/audit-accepted.sh`, a byte-identical copy per template that prints the accepted ids it let pass) and, for shapes with an image, by the `docker` and `release-image` scans, and the platform-owned check both jobs run first, which fails the build on an expired, unreasoned or too-long entry. One byte-identical check per template, copied by `scripts/sync-template-copies.py`; `cplat component release wait` applies the same rules before a tag, and the prod evidence names the accepted ids |
| `CLAUDE.md[.jinja]` | Shape-specific: recipe table, the "never call X directly" rule, a `### Spec first` section ([ADR-024](adr/024-spec-driven-bootstrap.md)), conventions, branch workflow **[checked]** |
| `devbox.json[.jinja]` `ci`, `.github/workflows/ci.yml`, `.claude/project-notes.md`, `CLAUDE.md[.jinja]` | Repo-owned companions ([ADR-031](adr/031-repo-owned-companions-for-skeleton-files.md)): the `ci` recipe ends with the `ci-extra` step and no template defines a `ci-extra` recipe; `ci.yml` has a `ci-extra` job running `devbox run ci-extra`; an empty `.claude/project-notes.md` is in `_skip_if_exists`; `CLAUDE.md` has a `## Where your additions go` section and ends with the `@.claude/project-notes.md` and `@docs/project-notes.md` imports (agents write the second: Claude Code protects `.claude/`) **[checked]** |
| `.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}.yml` | Issue forms that apply the `triage` label and require the fields `/issue:triage` needs ([ADR-025](adr/025-issue-triage.md)); in `_skip_if_exists` **[checked]** |
| `docs/backlog.md`, `docs/plan/` | Seed for spec-driven development ([ADR-024](adr/024-spec-driven-bootstrap.md)): the backlog skeleton (all shapes except system repo) and the plan directory; both in `_skip_if_exists` **[checked]** |
| `.claude/settings.json[.jinja]` | Enables the shape's plugin **and `shared`** and, for shapes driven by `/svc:*`, **`svc`** ([ADR-013 amendment](adr/013-plugin-auto-enable.md)); pins the marketplace ref |
| `.github/workflows/ci.yml` | `quality`, `test`, `security`, `pr-title`, `branch-name`, and `docker` for deployable shapes; the image scans upload their Trivy JSON as `image-scan-<arch>` (main) and `image-scan-release` (tag) artifacts, which the release gates read. A `changes` job decides per run ([ADR-151](adr/151-docs-only-prs-and-tags-run-no-code-gates.md)): a pull request that changes only `docs/**` and `CHANGELOG.md` runs `pr-title`, `spec-check` and `security` with `devbox run secrets-scan` alone, and the other code jobs report skipped, which satisfies a required check; `main` runs every job. A `v*` tag runs no gate again: its `main-ci` job checks that main's ci run on the tagged commit concluded success with `quality`, `test` and `security` passed, and only then `release-image` (or `publish`) runs. For the image shapes, a same-repository pull request pushes both architectures by digest, attests them and uploads the `image-record` artifact. On `main`, a `reuse` job checks whether the trees match and the PR changed no workflow, Dockerfile or `.trivyignore.yaml`. If so, the job `publish-reused` tags those digests and asks for the dev pin right away, and the gates report the PR's result in the run summary; otherwise every job runs as before and `docker-publish` and `pin-dev` do it after the gates. After the manifest is published, the job `attest` on `main` attests it (build provenance and one SBOM per architecture); nothing waits for it and it never fails the run ([ADR-185](adr/185-service-images-carry-provenance-and-sbom-attestations.md)) |
| `scripts/image-reuse.sh` | Image shapes: records a pull request's image digests and decides on `main` whether the merged PR's CI run can be reused. Platform-owned: one byte-identical copy per image template, copied by `scripts/sync-template-copies.py`, and free of Jinja tokens |
| `scripts/image-attest.sh` | Image shapes: decides on `main` what the job `attest` attests (build provenance, one SBOM per architecture) and prints its one notice or warning. Platform-owned: one byte-identical copy per image template, copied by `scripts/sync-template-copies.py`, and free of Jinja tokens |
| `Dockerfile` | Deployable shapes: multi-stage, non-root with a **numeric** `USER`, runs with a read-only root filesystem. **No `k8s/` directory** — the system repo generates manifests (ADR-017); `shapes.py check` fails if one appears |
| `docs/adr/000-bootstrap.md`, `docs/env-vars.md`, `README.md` | Project-owned after generation |

**Always re-templated vs project-owned.** Skeleton files (CI, devbox, Dockerfile, CLAUDE.md, lint config) are overwritten by `/platform:update`. Application files (`src/`, `app/`, `cmd/`, `internal/`, `tests/`, language manifests such as `go.mod`/`pom.xml`/`package.json` once created, `docs/adr/**`) go in `_skip_if_exists`.

### Repos that are not a component

| Shape | Template | Plugin | What the repo holds |
|---|---|---|---|
| `system` | `templates/system` | `gitops` | One system: `system.yaml`, rendered manifests, the system's own operators when it owns them |
| `cluster-gitops` | `templates/cluster-gitops` | `cluster` | One cluster: `cluster.yaml`, the shared operators and secret store, and the list of systems that run there ([ADR-060](adr/060-a-cluster-repo-owns-shared-services.md), [guide](CLUSTERS.md)). Not deployable, no library |

### Pitfalls found while building the Go, Java and web shapes

- **Use `_templates_suffix: .jinja`** for non-Python shapes. Without it every file is rendered and anything with `{{ }}` (GitHub Actions `${{ }}`, Argo `{{name}}`, JSX, Go templates) needs escaping. With it, only `*.jinja` files render; filenames and directory names always render (so `src/main/java/{{ package_path }}/` works).
- **Question order matters.** A default that references another question (`github.com/{{ github_org }}/…`) sees an empty value if that question comes later in `copier.yml`.
- **Derive, don't ask:** use `when: false` questions for computed values (`package_name`, `package_path`).
- **Ship lockfiles that make the CI render valid** when the toolchain cannot resolve them offline (Go: pre-resolved `go.mod`/`go.sum`, conditional on optional features; pnpm: `pnpm-workspace.yaml` with `allowBuilds`). Verify with the toolchain's own "tidy"/"frozen" command that the shipped files produce no diff.
- **Optional features:** gate files with `_exclude` entries like `"{% if not needs_x %}path{% endif %}"` — the pattern must match the *rendered* path, i.e. without the `.jinja` suffix.
- **Do not trust a render you have not run.** Run the recipes (`quality`, `test`, build) on a rendered project for *every* optional-feature combination; the template tests found lint failures, coverage-gate failures and Spring test-slice quirks that reading the files did not.
- **macOS:** `devbox run` that calls another `devbox run` breaks under `/tmp` (symlink to `/private/tmp` changes the generated script path mid-run: `pecheck: command not found`). Verify in `/private/tmp/...` or your home directory; it is not a template bug.

## 3. Plugin — `plugins/<plugin>/` (new or existing)

[checked for non-gitops plugins: agents exist] Agents: at minimum `coder` and `tester`; deployable shapes also `deployment`, `observability`, `release`. A new plugin needs `.claude-plugin/plugin.json`, an entry in `.claude-plugin/marketplace.json` with the **same version** (CI compares), a `README.md`, and `hooks/hooks.json` if the repo needs a SessionStart step. Rules every agent follows:

- Everything goes through `devbox run <recipe>`; one-off tool calls use `devbox run -- <tool> …`.
- `coder` writes the shape's idioms and never edits lock/format config by hand.
- `tester` never fixes bugs.
- `deployment` owns the image (Dockerfile, CI docker job, smoke start) and never writes manifests.
- `observability` verifies-then-extends the scaffolding the template ships.
- The `release` agent differs only in how the version is bumped ([ADR-012](adr/012-per-plugin-release-agent.md)).

The `/svc:*` orchestrators route to `<plugin>:<role>` through `cplat shape` (`scripts/cplat/shapecmd.py`, driven by `shapes.yml`); nothing in `svc` needs editing for a new backend shape.

## 4. Detection [checked]

- `scripts/detect-shape.sh`: add a `templates/<id>` case (primary) and a sniff rule positioned so it stays unambiguous ([ADR-008](adr/008-shape-detection.md)).
- `scripts/test-detect-shape.sh`: add a sniff fixture; the copier-answers fixtures iterate `shapes.yml` automatically.

## 5. CI and docs

- `.github/workflows/ci.yml`: a `smoke-test-<id>` job that renders the template (`--skip-tasks`, plus the optional-feature variants) and runs the real build/test/lint with the toolchain.
- `devbox.json` (platform): a `smoke-<id>` recipe, added to `smoke`.
- The shape's own workflows: every job `runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}`, the devbox install step guarded with `if: runner.environment == 'github-hosted'`, and a `docker` matrix that `vars.CI_DOCKER_MATRIX` can replace ([self-hosted runners](self-hosted-runners.md), checked by `tests/cplat/test_ci_templates.py`).
- Docs: `docs/AGENTS.md` (agents + model rationale), `docs/ADOPTING.md` (migration section), README tables, `docs/CHANGELOG.md`, and an ADR for any decision the PRD left open (stack choices).

## 6. Keeping dependency pins current

Dependabot cannot read `*.jinja` manifests, so the `bump-template-pins` workflow does it. It runs on Mondays, or you run it by hand. The script `scripts/bump_template_pins.py` works in four steps:

1. It renders the Java, TypeScript, .NET and Go shapes and `web-nextjs`.
2. Maven, npm-check-updates, `dotnet list package --highest-minor` or Go bump the rendered manifest (minor and patch only).
3. It copies each changed line back into the template when it is literal and unique.
4. It re-renders to verify.

The resulting pull request runs the normal smoke tests. To cover a new shape, add an entry to `UPDATERS` in the script.

**Locks.** After the bumps the script regenerates every template's `devbox.lock` from scratch (`devbox install` on the default render). A moved pin and a floating `@latest` both land in the same pull request. A template whose fresh install fails keeps its old lock, and the pull request body names it.

**Daily install check.** The `template-install` workflow renders every template of `shapes.yml` once a day, removes `devbox.lock`, runs `devbox install` and one command of each pinned tool. It uses one job per template and no cache, and a new template needs no change to it. A pull request installs the changed templates from their committed lock instead.

A package that does not install gets one open issue (labels `bug`, `triage`, `auto-filed`) that lists the templates it breaks. A later red run comments at most once a day. The first green run comments that it installs again, and a person closes the issue. A failed download is tried twice more before the job is red.

Setup: a repository secret `BUMP_TOKEN` (fine-grained, Contents + Pull requests write) makes CI start for the bot's pull request. Without it the PR says to close and reopen it.
