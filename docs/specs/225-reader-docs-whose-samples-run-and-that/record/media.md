# Media record (spec 225, AC-225.12)

The table of `docs/media.yml`: every screenshot and recording on a reader page, the command it shows, the platform version and the date it was made, and the pages that show it. The demo recording, its GIF and the screenshots under `site/public/demo/shots/` come from one local run on 2026-11-29 with sdlc-foundry 5.30.0 at commit `3d798a85`, in `~/work` with the system owner `demo-org`; steps that need GitHub were not recorded.

| File | Kind | Shows | Version | Date | Pages |
|---|---|---|---|---|---|
| `docs/img/console/inbox.jpg` | screenshot | /platform:ui: the Inbox with a promotion selected | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/new-or-ask.jpg` | screenshot | /platform:ui: the New or ask dialog with a described change | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/board.jpg` | screenshot | /platform:ui: the Board with the stage strip and the cards | 5.3.0 | 2026-10-27 | `docs/console.md`, `site/src/content/docs/index.mdx` |
| `docs/img/console/run-panel.jpg` | screenshot | /platform:ui: the panel of a stopped run with its diagnosis and ways forward | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/system.jpg` | screenshot | /platform:ui: the System page as a tree with a component opened | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/system-change.jpg` | screenshot | /platform:ui: the Change APIs form with the command and the system.yaml diff | 5.7.0 | 2026-11-04 | `docs/console.md` |
| `docs/img/console/help.jpg` | screenshot | /platform:ui: the help panel on the System page | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/guide.jpg` | screenshot | /platform:ui: the guide inside the console | 5.3.0 | 2026-10-27 | `docs/console.md` |
| `docs/img/console/how-it-works.jpg` | screenshot | /platform:ui: the How it works page with the eight stages | 5.7.0 | 2026-11-04 | `docs/console.md` |
| `site/public/demo/demo-run.cast.gz` | recording | cplat system new taskboard.yaml --no-github --org demo-org, cplat system set --env dev --observability lgtm, devbox run render, WITH_ARGO=0 devbox run cluster-up, docker build, k3d image import, devbox run pin, kubectl apply -k, curl of both health endpoints, cplat system status | 5.30.0 | 2026-11-29 | `site/src/content/docs/get-started/watch-a-run.mdx`, `site/src/content/docs/index.mdx` |
| `docs/img/demo.gif` | recording | cplat system new taskboard.yaml --no-github --org demo-org, cplat system set --env dev --observability lgtm, devbox run render, WITH_ARGO=0 devbox run cluster-up, docker build, k3d image import, devbox run pin, kubectl apply -k, curl of both health endpoints, cplat system status; the same recording as a GIF, 1.25 times faster | 5.30.0 | 2026-11-29 | `README.md` |
| `site/public/demo/shots/web.png` | screenshot | the taskboard web UI in prod in a browser | 5.12.1 | 2026-11-06 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/api-docs.png` | screenshot | the OpenAPI page of the taskboard API in a browser | 5.12.1 | 2026-11-06 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/argocd.png` | screenshot | Argo CD listing the taskboard applications | 5.12.1 | 2026-11-06 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/grafana.png` | screenshot | Grafana Explore with the request rate of the taskboard API | 5.12.1 | 2026-11-06 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/tempo.png` | screenshot | Grafana Explore with a Tempo trace of the taskboard API | 5.17.0 | 2026-11-10 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/loki.png` | screenshot | Grafana Explore with the Loki log lines of the taskboard API | 5.20.0 | 2026-11-12 | `site/src/content/docs/get-started/watch-a-run.mdx` |
| `site/public/demo/shots/k9s.png` | screenshot | k9s listing the pods of the local cluster | 5.12.1 | 2026-11-06 | `site/src/content/docs/get-started/watch-a-run.mdx` |
