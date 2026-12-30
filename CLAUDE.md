# CLAUDE.md

For Claude Code working inside the `ika100/sdlc-foundry` repo itself. This repo is **the source of truth** for the agents, slash commands and Copier templates of every repository generated from it: a change here reaches many downstream repos.

## Layout

- `plugins/<name>/`: agents, slash commands, hooks and settings of one plugin; `.claude-plugin/marketplace.json` is the catalog. Rules for changes: `.claude/rules/plugins.md`.
- `templates/<shape>/`: the Copier templates, with the plugin that holds their agents (registry: `shapes.yml`): `service-python`, `library-python` (`svc`); `service-java`, `library-java` (`svc-java`); `service-go` (`svc-go`); `service-typescript`, `library-typescript` (`svc-ts`); `service-dotnet`, `library-dotnet` (`svc-dotnet`); `web-nextjs` (`web`); `system` (`system`); `cluster-gitops` (`cluster`). Rules for changes: `.claude/rules/templates.md`.
- `scripts/cplat/`: the tested CLI behind the commands; its tests are in `tests/cplat/`, the full cluster test in `tests/e2e/`.
- `docs/`: `specs/` (the platform's own specs, indexed in `backlog.md`), `adr/` (decisions), `AGENTS.md` (orchestration model: read it before changing agents or commands).

The two rules files load by themselves when Claude opens a matching file; read them yourself before you plan or create one.

## Conventions

- **Platform changes start with a spec:** `/component:spec <description>` (the repo declares `shape: platform`, so plan, build, verify and ship work as in a component repo). Write an ADR for a decision that outlives the change; keep `cplat spec check` green.
- **One worktree per session.** Do branch work in its own `git worktree`, because several sessions share this clone. Never `git stash`: all worktrees share one stash, so you could take another session's changes.
- **Sign off every commit** with `git commit -s`; CI checks each commit of the PR.
- **A PR that conflicts with `main`: stop and ask the maintainer.** Do not resolve it by hand, because the other change may alter what yours should do.
- **Never dismiss a code-scanning alert.** Change the code so that it goes away, or ask the maintainer.
- **Changelog entries are fragments:** one file `docs/changelog.d/<id>-<slug>.<breaking|added|changed|fixed>.md` (`<id>`: the issue, or the spec number; format in its README), never `docs/CHANGELOG.md`, so parallel PRs do not conflict. Tests find an entry by its version heading or by content (`changelog_entry` in `tests/cplat/changelog_support.py`), because the release moves the fragments, and check plugin versions with `>=`.
- **No backwards-compat hacks for an old marketplace ref.** A breaking change is a new major version with its migration in the changelog.
- **Before the PR:** `cplat platform pr-check --title "<title>" --body-file <body> [--fix]` checks title, spec rule, fragment, plugin versions, sign-off and links as CI does.
- **Wait for CI with `cplat pr wait <pr> [-R owner/repo] [--merge]`**, never a hand-written polling loop: it stops at the first red check and reruns stuck runs once.
- **Releases** go through `cplat platform release` (CONTRIBUTING.md, Releases), never a hand-made tag.

## Checks before pushing

```bash
devbox run validate   # marketplace.json, every plugin.json and hooks.json
devbox run test-fast  # the cplat tests the change can affect (--full: all)
devbox run ci         # the repository checks (scripts/ci-local.sh)
```

CONTRIBUTING.md has the setup, every single check and the pull request rules.
