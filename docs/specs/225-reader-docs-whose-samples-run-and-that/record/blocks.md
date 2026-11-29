# Verification record: every marked block

Platform 5.30.0 (latest released in `docs/CHANGELOG.md`), commit `27305368` on `main` (reader pages as run on `e82436c7` of the spec 225 branch), 2026-11-28.

Results: `fast` blocks ran in `docsamples_run.py --mode fast` (3 run, 0 failed); `illustration` blocks passed when they parse (`check-docs.py`); `manual` blocks were not run: each needs GitHub, Claude Code, a real cluster or a block before it (the default `cluster-up` reads the GitHub login for Argo CD). No `e2e` or `output` block exists yet.

| Page | Line | Marker | Result |
|---|---|---|---|
| docs/QUICKSTART.md | 47 | illustration | passed |
| docs/QUICKSTART.md | 72 | manual | manual: starts a k3d cluster in Docker and reads your GitHub login |
| docs/QUICKSTART.md | 88 | manual | manual: needs the repositories and the merged pull requests from steps 2 and 3 on GitHub |
| docs/QUICKSTART.md | 121 | manual | manual: needs the feature shipped in step 5 |
| docs/QUICKSTART.md | 157 | manual | manual: removes the cluster and deletes your GitHub repositories |
| docs/USER-JOURNEY.md | 136 | manual | manual: needs the repository created in this chapter, devbox and network access |
| docs/console.md | 117 | illustration | passed |
| docs/autonomy.md | 24 | illustration | passed |
| docs/autonomy.md | 92 | manual | manual: slash commands run in Claude Code against a system repo |
| docs/dispatch.md | 17 | illustration | passed |
| docs/dispatch.md | 66 | illustration | passed |
| docs/unattended-delivery.md | 28 | manual | manual: starts Claude Code sessions on a real repository and needs a Claude account |
| docs/ADOPTING.md | 41 | fast | passed |
| docs/ADOPTING.md | 96 | manual | manual: edits the in-tree agent definitions of an existing repo |
| docs/ADOPTING.md | 123 | illustration | passed |
| docs/BACKUP-AND-RESTORE.md | 20 | illustration | passed |
| docs/DOMAIN-MODEL.md | 97 | illustration | passed |
| docs/DOMAIN-MODEL.md | 223 | illustration | passed |
| docs/DOMAIN-MODEL.md | 232 | illustration | passed |
| docs/DOMAIN-MODEL.md | 241 | illustration | passed |
| docs/DOMAIN-MODEL.md | 251 | illustration | passed |
| site/src/content/docs/concepts/domain-model.md | 38 | fast | passed |
| site/src/content/docs/get-started/local-cluster.md | 21 | manual | manual: starts, opens and removes a k3d cluster in Docker with your GitHub login |
| site/src/content/docs/get-started/local-cluster.md | 40 | illustration | passed |
| site/src/content/docs/get-started/local-cluster.md | 56 | manual | manual: creates a k3d cluster in Docker with your GitHub login |
| site/src/content/docs/index.mdx | 116 | illustration | passed |
| site/src/content/docs/scenarios/addons-secrets-observability.md | 24 | manual | manual: needs the local cluster, a Claude Code session and a secret prompt |
| site/src/content/docs/scenarios/own-clusters.md | 19 | manual | manual: bootstraps a real cluster with a read-only token |
| site/src/content/docs/scenarios/ship-a-product.md | 14 | fast | passed |
| site/src/content/docs/scenarios/ship-a-product.md | 40 | manual | manual: needs the local cluster and GitHub credentials |
