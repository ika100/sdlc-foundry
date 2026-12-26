# Troubleshooting

This page is for you when something fails: an image push, an image pull, a plugin that does not update, or a run nobody is watching. Each entry names the symptom and the fix.

## Unattended runs

[Specs](GLOSSARY.md#spec), plans and builds can run without anyone at the keyboard (`claude -p`, `/loop`, `/schedule`, CI). Five things differ from an interactive session:

- **Background agents:** headless Claude Code stops background subagents after 600 s ("Background tasks still running after 600s; terminating"). `/system:ship` ships each repo in its own session, so it is not affected. For your own long headless runs set `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`.
- **Permissions:** nobody answers prompts, so run with `--permission-mode acceptEdits` plus the template allowlist, or `bypassPermissions` in a throwaway workspace.
- **Workspace trust:** in a workspace that was never opened interactively, Claude Code ignores the project's `permissions.allow` list but still applies its `ask` list. Open the repo once interactively (accept the trust dialog) to use the template allowlist.
- **Pull requests:** `gh pr create` is in the `ask` list on purpose. Unattended pipelines push the branch and end with the exact `gh pr create` command to run. `/component:ship` is the exception: `cplat component ship` pushes the spec's feature branch, opens the PR and merges it after green CI itself ([ADR-028](adr/028-unattended-delivery-without-branch-protection.md)).
- **Keeping a run going:** `cplat headless "/component:ship <NNN>"` runs `claude -p` with `--permission-mode acceptEdits`. That allows edits inside the repo and the allowlist, nothing else, with no prompts. It resumes an unfinished ship run in fresh sessions. `--quiet 23:30-07:00` keeps it out of a window, for example nightly jobs that share the subscription. The guide: [unattended-delivery.md](unattended-delivery.md).

## Troubleshooting

- **`403 Forbidden` when CI pushes the image to GHCR.** The package must be linked to the repository. Generated Dockerfiles carry `org.opencontainers.image.source`, which links a new package automatically on its first push. If the package already exists without a link (created by hand or by an older template), open `https://github.com/users/<user>/packages/container/<package>/settings` (organisations: the org's package settings), choose **Manage Actions access**, add the repository with role **Write**.
- **`ImagePullBackOff` in the local [cluster](GLOSSARY.md#cluster).** `cluster.yaml` needs `external-secrets` in `operators` and `pullSecret: {key: ghcr-read, registry: ghcr.io}`. `/system:new` writes both since 6.0.1. For an older setup, [add them](CLUSTERS.md), render and merge. `devbox run cluster-up` then fills the local store entry from your `gh` login; the token needs `read:packages` (`gh auth refresh -s read:packages`, `/platform:doctor` checks it). Use `PULL_TOKEN` for a narrower token.
- **Plugins stopped updating or `/platform:doctor` says a plugin is installed from the old marketplace name.** The marketplace was renamed to `sdlc-foundry` in v3.0.0. Reinstall: `/plugin marketplace remove <old-name>`, add the `sdlc-foundry` marketplace as the README's install section shows, then `/plugin install <name>@sdlc-foundry` for each plugin, and restart Claude Code. In each generated repo run `/platform:update` so `.claude/settings.json` points at the new marketplace.
- **Something else looks like a platform bug.** Run `/issue:report` (see the README).
