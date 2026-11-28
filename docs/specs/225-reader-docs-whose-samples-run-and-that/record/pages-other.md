# Pages group "other": statements compared with the code

| Page | Result |
|---|---|
| README.md | fixed: component list named only Python, Java, Go and Next.js; now includes TypeScript and .NET |
| site/src/content/docs/index.mdx | fixed: "Scaffold any shape" card and the resources card listed too little (TypeScript, .NET, websites; buckets, caches, brokers); the `system.yaml` YAML block is marked `illustration` |
| site/src/content/docs/compare.md | fixed: generated components now include TypeScript and .NET |
| site/src/content/docs/problem.md | consistent (historical defects of 1.x; no behaviour claim of today) |
| site/src/content/docs/value.md | fixed: language list; Postgres "no backups or point-in-time recovery" was wrong (backups and restore exist); "protected main" replaced by merges that wait for CI (ADR-028) |
| site/src/content/docs/vision/index.md | fixed: roadmap listed shipped items as Next or Later (backups, release automation, multi-cluster guidance) |

Not checkable: measured numbers (7,500 tests, token, minute and cost figures, build times) stay as cited from docs/PERFORMANCE.md and docs/BASELINES.md; comparisons with other tools are external claims. Pooling for Postgres was not found in render.py (only the CRD name), so the "no pooling" limit stays. The autonomy levels list in compare.md names four of the five `LEVELS`; `improve` acts as `act` and is left out.

## Statements compared, with their sources

- Starter set `shared`, `system`, `component`, `platform`; Claude Code 2.1.311: `plugins/starter/.claude-plugin/plugin.json`, `plugins/starter/README.md`.
- Shapes and languages: `shapes.yml` (service/library for python, java, go, typescript, dotnet; web-nextjs; gitops-app; cluster-gitops).
- Slash commands named on the pages (`/system:new`, `/component:spec|plan|build|ship|fix|new|add`, `/resource:add|backup|restore`, `/instance:promote`, `/platform:doctor|fleet|ui`, `/issue:report`, `/system:ship`): `plugins/*/commands/*.md`.
- Run budget 180 min, 60 calls, 6 reruns, $15: `scripts/cplat/budget.py` DEFAULTS.
- Alert poll every 15 minutes: `scripts/cplat/alerts.py` docstring.
- Autonomy levels and limits (files, lines, regression test, second review, merges per day, window, undo 24 h): `scripts/cplat/autonomy.py`.
- `cplat spec trace --chain`: `scripts/cplat/spec_chain.py`; `cplat spec test-diff`: `scripts/cplat/runs_agents.py` (refused-test-diff).
- Resource types database, bucket, cache, broker: `templates/gitops-app/scripts/render.py` RESOURCE_TYPES; backup schedule and retention keys there.
- `devbox run bootstrap`, `cluster-up`: `templates/gitops-app/devbox.json`, `templates/cluster-gitops/devbox.json`.
- No branch protection, merges wait for CI in code: `docs/adr/028-unattended-delivery-without-branch-protection.md`.
