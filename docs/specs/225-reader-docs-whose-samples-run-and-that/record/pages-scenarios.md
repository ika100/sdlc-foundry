# Pages group "scenarios" (task c3)

| Page | Result |
|---|---|
| `site/src/content/docs/scenarios/addons-secrets-observability.md` | consistent |
| `site/src/content/docs/scenarios/adopt-existing.md` | consistent |
| `site/src/content/docs/scenarios/backup-and-restore.md` | consistent |
| `site/src/content/docs/scenarios/build-a-feature.md` | fixed: the shape list named Python, Java, Go and Next.js; it now adds TypeScript and .NET |
| `site/src/content/docs/scenarios/extend-the-platform.md` | fixed: Redis is no longer missing (the `cache` type is Valkey); `detection` added to the registry fields; `detect-shape.sh` has two lists; resource types are `RESOURCE_TYPES` in `render.py` |
| `site/src/content/docs/scenarios/harden-for-audit.md` | fixed: "the Postgres resource has no backup policy" is wrong since database backups exist; it now points to the backup scenario |
| `site/src/content/docs/scenarios/index.md` | consistent |
| `site/src/content/docs/scenarios/own-clusters.md` | fixed: `/cluster:add` named `acme/shop` and `acme/todo`; the GitOps repository of a system is `<system>-gitops` (`scripts/cplat/newapp.py`), now `acme/shop-gitops` and `acme/todo-gitops` |
| `site/src/content/docs/scenarios/project-management-app.md` | consistent |
| `site/src/content/docs/scenarios/promote-safely.md` | fixed: `--accept-digest-mismatch` reason is a sentence of 3 or more words |
| `site/src/content/docs/scenarios/ship-a-product.md` | fixed: the GitOps repository was called `shop` and `--system acme/shop`; `/system:new` creates `shop-gitops` (`scripts/cplat/newapp.py`), now named so in four places |

Blocks: fast 1 (`ship-a-product.md` shop.yml), manual 3 (`cluster-up` twice, `bootstrap`). The slash-command blocks are `text` fences and need no marker.

## Statements compared

- Resource flags `--type`, `--external`, `--storage`, types database/bucket/cache/broker, Valkey cache, NATS broker, no `resource add observability`: `plugins/resource/commands/add.md`.
- `/resource:backup` flags `--to --schedule --retention`; first backup at creation: `plugins/resource/commands/backup.md`, `scripts/cplat/dbbackup.py` (#927).
- `/resource:restore` `--to`, `--switch`, `--discard`, `--confirm prod`; `/resource:query --copy`; `/resource:upgrade` one environment per PR: the matching command files.
- Backup-failure alert after an hour: `scripts/cplat/alertsources.py`.
- `/component:add` flags `--uses --provides --consumes --generate --secret --secret-ref --expose --env --from-k8s`: `scripts/cplat/compose.py`.
- `/instance:promote` flags and reasons: `scripts/cplat/promote.py`; environment limit text: `scripts/cplat/envlimit.py`; `pin-staging` and `promote: after-dev-smoke` in new gitops-apps: `templates/gitops-app` (`CLAUDE.md.jinja`, `system.yaml.jinja`, `pin-staging.yml`).
- Ship budget 180 minutes, 60 invocations, $15: `scripts/cplat/budget.py` DEFAULTS; `--here`: `plugins/component/commands/ship.md`.
- Policy default audit in dev and staging, enforce in prod; `operators: owner`: `templates/gitops-app/scripts/render.py`.
- Dependabot monthly, SBOM retention 90 days: `templates/service-python/.github`.
- `REPO_TOKEN`, `PULL_TOKEN`, `LOCAL_HTTP_PORT=auto`: `templates/gitops-app/scripts/local-cluster.sh`.
- `/system:new` flags `--public`, manifest `data:` passed as `--data`: `scripts/cplat/newapp.py`, `scripts/cplat/newsvc.py`.
- `/cluster:*` usage and `--secret-store` rule: `plugins/cluster/commands/*.md`, `scripts/cplat/clusterrepo.py`.
- Description limit 260 characters, shape registry fields, detect-shape lists: `scripts/shapes.py`, `shapes.yml`, `scripts/detect-shape.sh`.

Not checkable here: measured cost ($1.20 to $1.60 per ship), the browser verification of the sample app, Argo CD and Grafana behaviour (need a cluster), and the cluster repo CI messages beyond `templates/cluster-gitops/scripts/check.py` (not read in full).
