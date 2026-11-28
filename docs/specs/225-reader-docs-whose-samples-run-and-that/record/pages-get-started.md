# Statements checked: get-started pages

Platform 5.30.0, branch of spec 225, 2026-11-28.

| Page | Result |
|---|---|
| `docs/QUICKSTART.md` | fixed: `/system:new` is confirmed by the command itself (no "say yes"); the first-run manual step (`GITOPS_TOKEN`) added; `/component:set --expose` merges its own pull request; blocks marked |
| `site/src/content/docs/get-started/local-cluster.md` | fixed: External Secrets and Kyverno are installed by default, the other operators listed; namespace and pull secret names exact; `<app>` explained; blocks marked |
| `site/src/content/docs/get-started/watch-a-run.mdx` | not checkable: no code blocks; the steps, commands and times come from `site/src/components/demo-steps.ts` and the recording (a later group); the page links the public demo organisation by design |

## Blocks

| Page | Markers |
|---|---|
| QUICKSTART | 1 illustration (`taskboard.yaml`, has `<your-github-user>`), 4 manual (cluster-up, two curl, clean-up) |
| local-cluster | 3 manual (cluster commands, `LOCAL_HTTP_PORT` example), 1 illustration (kubectl with `<app>`) |
| watch-a-run | none |

No `fast` or `e2e` block: every command needs Docker, GitHub or the shipped repositories. No `output` block.

## Statements compared

- `/system:new` shows a dry-run plan, then runs on the user's request, `[outward]` marks, two repositories, one pull request adding to `system.yaml`, `--resume`, refusal of a taken name: `plugins/system/commands/new.md`, `scripts/cplat/newapp.py` (`plan`, `execute`, `resolve`).
- Next step `GITOPS_TOKEN` (fine-grained token, `gh secret set`): `scripts/cplat/newsvc.py` `token_step`, `newapp.py` `execute`.
- `/component:set --expose` merges the exposure pull request unless told not to: `plugins/component/commands/set.md` step 3.
- Host `taskboard-api.taskboard-dev.localhost`: `templates/gitops-app/scripts/render.py` default `{component}.{system}-dev.localhost`.
- `/component:spec`, `approve <id>`, `/component:ship <id>` resume and unattended flow: `plugins/component/commands/spec.md`, `ship.md`.
- `/platform:doctor` rows and fix commands, `gh auth refresh -s`: `scripts/cplat/doctor.py`, `plugins/platform/commands/doctor.md`.
- `starter` plugin set and 2.1.311: `plugins/starter/.claude-plugin/plugin.json`, `plugins/starter/README.md` (generated region).
- `cluster-up`/`-down`/`-ui` recipes: `templates/gitops-app/devbox.json`.
- Cluster name `<app>-local`, port 8088 or next free, `LOCAL_HTTP_PORT`, pinned k3s, Traefik Gateway, namespaces and `ghcr-pull`, `REPO_TOKEN`/`PULL_TOKEN`, `WITH_*` switches, operators by file: `templates/gitops-app/scripts/local-cluster.sh`.
- Configuration anchor `devbox-run-cluster-up-local-clustersh`: `site/scripts/generate-reference.mjs`.
- `KUBE_CONTEXT=<context> devbox run bootstrap`: `templates/gitops-app/devbox.json`.
