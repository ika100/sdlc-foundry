# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

**{{ project_name }}** — {{ description }}

Owned by {{ owner_team }}. Python module: `{{ module_name }}`. Released as a wheel and a source archive on the GitHub release of each tag (no Docker image, no deployment).

## Development Environment

```bash
devbox shell        # enter the dev environment
devbox run quality  # ruff + mypy
devbox run test     # pytest with coverage
```

Canonical `devbox run` scripts:

| Script | Purpose |
|---|---|
| `test` | pytest with coverage (`--cov={{ module_name }}`) |
| `test-fast` | quick pytest |
| `lint` | `ruff check` + `ruff format --check` |
| `lint-fix` | `ruff check --fix` + `ruff format` |
| `quality` | lint + typecheck |
| `audit` | pip-audit on `uv.lock`; ids accepted in `.trivyignore.yaml` (reason, expiry at most 30 days ahead) pass and are printed |
| `secrets-scan` | detect-secrets |
| `bandit` | bandit |
| `security` | audit + secrets-scan + bandit |
| `secrets-baseline` | refresh `.secrets.baseline.json` with fixed flags, stage it (`git add`) and print the new or moved entries to audit (never run `detect-secrets scan` by hand) |
| `ci` | `quality` + `test` + `security`: the gates CI runs, then `ci-extra` when your repo defines it; run it before every push |
| `publish` | `publish vX.Y.Z [--dry-run]`: build the wheel and source archive, check their version is the tag's, attach them to the GitHub release (CI runs it on the tag) |

**Rule for every agent: never call `ruff`, `mypy`, `pytest`, `pip`, or `uv add` directly. Always `devbox run <script>`.**

## Claude Code agents

**Install the plugins once.** `.claude/settings.json` only enables them: a plugin installed at project scope for another directory does not count here, and without them `cplat` is not on the PATH and the slash commands are missing. Install them once at user scope (it leaves `.claude/settings.json` as it is; first `claude plugin marketplace add ika100/sdlc-foundry` when `claude plugin marketplace list` lacks it), then start a new Claude Code session; `cplat component ready` confirms them:

```bash
for p in component api instance issue platform svc shared; do claude plugin install "$p@sdlc-foundry"; done
```

Agents and slash commands come from the [`ika100/sdlc-foundry`](https://github.com/ika100/sdlc-foundry) marketplace, enabled in `.claude/settings.json`; each command's description says what it does. Read the platform's `docs/AGENTS.md` for the full orchestration model.

### Spec first

A feature starts with a spec, not code ([ADR-026](https://github.com/ika100/sdlc-foundry/blob/main/docs/adr/026-feature-specs.md)): `/component:spec <description>` writes `docs/specs/<NNN>-<slug>/spec.md` with acceptance criteria `AC-<NNN>.<n>` and asks you its open questions; approve it (`/component:spec approve <NNN>`), plan it (`/component:plan <NNN>`), then build it (`/component:build <NNN>`): acceptance tests are written from the criteria first and fail, the code makes them pass, a reviewer checks the result against the spec, and the PR lists every criterion. Tests that name a criterion are the spec in code: never weaken them; change the spec instead (`/component:spec --amend <NNN> <change>`). `/component:spec --all` shows where each spec stands; `devbox run spec-check` validates every spec and traces built ones to their tests (also the warn-only `specs` CI workflow). Small changes and bug fixes (`/component:fix`) need no spec, but stop when they would change a criterion.

## Releasing the package

`/component:release` tags `main`'s head `vX.Y.Z`. The tag's CI run checks that main's ci run on that commit passed every gate (`main-ci`), then its `publish` job runs `devbox run publish vX.Y.Z` ([ADR-125](https://github.com/ika100/sdlc-foundry/blob/main/docs/adr/125-library-releases-publish-to-github-on-the-tag.md)): it builds `dist/{{ project_name | replace('-', '_') }}-X.Y.Z-py3-none-any.whl` and `dist/{{ project_name | replace('-', '_') }}-X.Y.Z.tar.gz`, fails before uploading anything when their version is not the tag's (the version comes from the tag), and attaches both to the GitHub release `vX.Y.Z`, which it creates when missing. A rerun replaces the files. `devbox run publish vX.Y.Z --dry-run` builds and checks locally without touching GitHub.

Another repo installs a released version by adding one of these to `dependencies` in its `pyproject.toml` (then its own `devbox run` recipes sync it):

- public repo: `"{{ project_name }} @ https://github.com/{{ github_org }}/{{ project_name }}/releases/download/vX.Y.Z/{{ project_name | replace('-', '_') }}-X.Y.Z-py3-none-any.whl"`
- private repo: `"{{ project_name }} @ git+https://github.com/{{ github_org }}/{{ project_name }}@vX.Y.Z"`; git needs a token that can read this repo (locally your `gh auth setup-git` credential, in the consumer's CI a secret with Contents read on this repo, set as git credential before the install).

## Where your additions go

Updates (`/platform:update`) overwrite the skeleton files below. Put your own work next to them, where an update keeps it:

| Updates overwrite | Your additions go in |
|---|---|
| the template's recipes in `devbox.json` (including `ci`) | gates: the `ci-extra` recipe (`devbox run ci` and the `ci-extra` CI check run it); other tools: recipes of your own in `devbox.json` (kept) |
| `.github/workflows/ci.yml` | a workflow file of your own in `.github/workflows/` |
| `.claude/settings.json` | your own permission entries (allow, ask, deny) in it; they are kept |
| `CLAUDE.md` | `docs/project-notes.md` (guidance, deliberate deviations from the skeleton) |
| other skeleton files (Dockerfile, lint config ...) | nowhere: propose the change to the platform (`/issue:report`) |

CI runs every job on `ubuntu-latest` unless the repository variable `CI_RUNNER` names a runner label. Set it when jobs stay queued without starting (a GitHub Enterprise host whose organization provides its own runners) or for self-hosted runners: `gh variable set CI_RUNNER --body <label>`; `cplat platform doctor` reminds you on such a host ([self-hosted runners](https://github.com/ika100/sdlc-foundry/blob/main/docs/self-hosted-runners.md)).

## Conventions

- Library, not a service — no HTTP entry point, no `/health` endpoint
- Public API in `src/{{ module_name }}/__init__.py`
- Tests in `tests/`, fixtures in `conftest.py`
- Branch naming: `feature/`, `fix/`, `chore/`, `docs/`, `refactor/`, `release/`
- Conventional commits in PR titles

## Project notes

Project-specific guidance for Claude Code, and every deliberate deviation from the skeleton, goes in `docs/project-notes.md` (create it when needed). Plans and agents write that file, never `.claude/project-notes.md`: Claude Code protects files under `.claude/`, so an unattended run cannot write them. Both files are loaded below; updates change neither.

@.claude/project-notes.md
@docs/project-notes.md
