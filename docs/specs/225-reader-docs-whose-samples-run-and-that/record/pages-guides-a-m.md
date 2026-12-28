# Pages, guides A to M (task c4)

Platform version: latest released section of `docs/CHANGELOG.md`, branch of spec 225 (pr1). Date: 2026-11-28.

| Page | Result |
|---|---|
| `docs/ADOPTING.md` | fixed: `cplat smoke` of the 4.7 table no longer in a code span (is `cplat instance verify`); `/component:new` options completed (`--public`, `--no-github`, `--dir`, `--data`, `--dry-run`, `--org` default); topic purpose corrected; "four things differ" counted five; command and agent list after adoption completed; the GitOps repo of `/system:new` is `<system>-gitops`, not `<system>` |
| `docs/ARCHITECTURE.md` | fixed: plugin list (was seven 4.x plugins), `/svc:*` orchestrators, `promote` agent that does not exist, ApplicationSet discovery by GitHub topic (now generated list generators), platform GitOps repo (now cluster repo), shape list lacks `cluster-gitops` |
| `docs/BACKUP-AND-RESTORE.md` | consistent |
| `docs/CLUSTERS.md` | consistent |
| `docs/DOMAIN-MODEL.md` | consistent |
| `docs/HOW-IT-WORKS.md` | fixed: diagram label named 4.x plugins; resources paragraph said backups are not provided (they are; pooling is not) and named only postgres |
| `docs/autonomy.md` | consistent |
| `docs/console.md` | consistent |
| `docs/dispatch.md` | consistent |

## Blocks by marker

- `ADOPTING.md`, fast: 1 (manifest, `file=manifest.yaml`), illustration: 1 (`.copier-answers.yml` with placeholders), manual: 1 (removes in-tree agents of an existing repo)
- `BACKUP-AND-RESTORE.md`, fast: 0, illustration: 1, manual: 0
- `DOMAIN-MODEL.md`, fast: 0, illustration: 5, manual: 0
- `autonomy.md`, fast: 0, illustration: 1, manual: 1 (slash commands in Claude Code)
- `console.md`, fast: 0, illustration: 1, manual: 0
- `dispatch.md`, fast: 0, illustration: 2, manual: 0

## Statements compared

- ADOPTING: `/component:new` flags and type/lang table (`scripts/cplat/newsvc.py`, `plugins/component/commands/new.md`); template answers of service-python (`templates/service-python/copier.yml`); `enabledPlugins` (`templates/*/.claude/settings.json`); `cplat adopt` behaviour (`scripts/cplat/adopt.py`); SessionStart hooks (`plugins/*/hooks/hooks.json`); command and agent lists (`plugins/*/commands`, `plugins/*/agents`); `cplat headless` flags (`scripts/cplat/headless.py`); `/platform:fleet` usage.
- ARCHITECTURE: plugins (`plugins/`), shapes (`shapes.yml`), ApplicationSet generators (`templates/gitops-app/scripts/render.py`), topic check (`scripts/cplat/compose.py`).
- BACKUP-AND-RESTORE: flags, schedule words, defaults and the 30 minute wait (`scripts/cplat/dbbackup.py`, `dbbackupset.py`, command files of `resource` and `system`).
- CLUSTERS: `/cluster:*` usage lines (`plugins/cluster/commands`).
- autonomy: levels, caps, defaults (`scripts/cplat/autonomy.py`), flags and verbs (`scripts/cplat/autonomycmd.py`).
- dispatch: policy defaults and ranges (`scripts/cplat/dispatch_policy.py`), wait timeout (`dispatch.py`).
- HOW-IT-WORKS: `pin-dev`/`pin-staging` workflows (`templates/gitops-app/.github/workflows`), `promote: after-dev-smoke`, `/system:status --context`, resource types (`plugins/resource/commands/add.md`).
- console: start flags (`plugins/platform/commands/ui.md`), stage table against the page's own text.

Not checkable here: the behaviour of the cluster, GitHub and Argo CD steps in HOW-IT-WORKS, CLUSTERS and BACKUP-AND-RESTORE (needs a cluster); the sizes, timings and quotas in DOMAIN-MODEL's resource sections beyond the rendered keys.

Note: `plugins/resource/commands/add.md` says "PITR ... not provided", which contradicts BACKUP-AND-RESTORE.md (restore to a point in time exists); the command file is outside this task.
