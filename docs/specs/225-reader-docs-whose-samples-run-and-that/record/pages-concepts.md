# Pages: concepts

| Page | Result |
|---|---|
| `site/src/content/docs/concepts/addons.md` | fixed: Postgres majors said 15 to 18; render.py renders 15 but only 16 to 18 are upgrade targets (15 is deprecated) |
| `site/src/content/docs/concepts/agents.md` | consistent |
| `site/src/content/docs/concepts/domain-model.md` | fixed: the one `system.yaml` block was unmarked (now `fast`, a valid manifest) |
| `site/src/content/docs/concepts/environments.md` | fixed: staging tag was `sha-<first 7>`; promote.py pins `sha-<40-character commit>` |
| `site/src/content/docs/concepts/gitops-model.md` | consistent |
| `site/src/content/docs/concepts/guard-rails.md` | consistent |
| `site/src/content/docs/concepts/index.md` | consistent |
| `site/src/content/docs/concepts/secrets.md` | not checkable: the External Secrets behaviour needs a cluster; the declaration modes match render.py |
| `site/src/content/docs/concepts/shapes.md` | fixed: `cluster-gitops` was missing from the list; added the generated `shapes` region |

Blocks: `domain-model.md:37` `fast` (yaml). The `mermaid` block of gitops-model.md needs no marker.

## Statements compared

- Verbs per noun (domain-model): `plugins/{system,component,api,resource,cluster,instance,issue,platform}/commands/*.md`.
- Budget 180 minutes, 60 invocations, 6 reruns, $15; `--budget KEY=VALUE`: `scripts/cplat/budget.py` DEFAULTS, `headless.py`.
- Coordinator model Sonnet by default, `coordinator_model` in `.platform-settings.yml` or the user settings file: `scripts/cplat/settings.py`.
- Policy modes audit/enforce/off, defaults Audit in dev and staging, Enforce in prod: `templates/gitops-app/scripts/render.py`.
- Staging pin and `--accept-digest-mismatch` with a reason: `scripts/cplat/promote.py`; `after-dev-smoke` or `manual`: `model.py`.
- Postgres versions, cache `maxmemory` 80 % and `allkeys-lru`, bucket name at most 45 characters: `render.py`.
- Alert poll every 15 minutes, issue title `[auto] [alert]`: `templates/gitops-app/.github/workflows/alerts.yml`, `scripts/cplat/alertissues.py`.
- Shape ids: `shapes.yml` (generated region).
