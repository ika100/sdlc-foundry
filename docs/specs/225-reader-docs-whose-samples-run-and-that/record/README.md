# Verification record of the real run (spec 225, task r1)

- Platform version: 5.30.0 (latest released in `docs/CHANGELOG.md`), pinned to commit `27305368` on `main` (the squash merge of #1132). The run itself was on `e82436c7` of the spec 225 branch, whose reader pages are the same.
- Date: 2026-11-28.
- Machine: macOS (Apple silicon), Docker Desktop, k3d 5.9.0 (k3s 1.32.5).

What ran: `docsamples_run.py --mode fast` over all reader pages, and the cluster e2e `E2E_PART=core bash tests/e2e/run.sh` (ended `E2E OK`; its doc-block step printed `doc blocks: 0 run, 0 failed`, since no block is marked `e2e`).
Why no block is `e2e`: the quickstart `curl` blocks call `/health` and `/tasks` of a Python `taskboard-api`, but the e2e system `e2e-api` is a Java service (`/actuator/health/readiness`, no `/tasks`), and `curl` exits 0 on a 404, so a run would pass without proving the sample; `local-cluster.md` has only `cluster-up` blocks (they read the GitHub login) and one illustration. They stay `manual` with their reasons. The e2e was not rerun for this round: no marker changed, so its result stands.
The first e2e run found that the doc-block step needed PyYAML that plain `python3` lacks (`No module named 'yaml'`); it was run once with a `python3` shim, then fixed in `tests/e2e/run.sh` (the step runs through `uv run --with-requirements requirements-test.txt`) and rerun without the shim: `E2E OK`, `doc blocks: 0 run, 0 failed`.
The run found no wrong sample, so no page changed because of it. The reviewer later found, by reading the pages against the code, the GitOps repository name in `ship-a-product.md`, `own-clusters.md` and `ADOPTING.md` (`<system>-gitops`) and hand-written starter and shape lists; both are fixed on commit `e82436c7`.

Results per block (30 marked blocks):

| Result | Count |
|---|---|
| passed | 17 |
| fixed | 0 |
| manual (not run, reason named) | 13 |

- Blocks: [blocks.md](blocks.md)
- Pages, statements compared: [get-started](pages-get-started.md), [concepts](pages-concepts.md), [scenarios](pages-scenarios.md), [guides A to M](pages-guides-a-m.md), [guides N to Z](pages-guides-n-z.md), [other pages](pages-other.md)

Later change (PR 3 of the spec): `site/src/content/docs/get-started/local-cluster.md` became `local-cluster.mdx` (Starlight steps, asides and tabs). Its three blocks keep their markers and results from this run: line 21 `manual` (starts, opens and removes a k3d cluster in Docker with your GitHub login), line 40 `illustration` (passed), line 56 `manual` (creates a k3d cluster in Docker with your GitHub login). `blocks.md` lists only pages that exist under the same path at the pinned commit, so these rows moved here.

Blocks added in PR 3, after the run: the macOS and Linux install tabs, `docs/QUICKSTART.md:24` and `:32` and `site/src/content/docs/get-started/local-cluster.mdx:18` and `:27`, each `manual: installs software on your machine` (they install devbox or Docker on the reader's machine, so they are not run). With them the reader pages hold 34 marked blocks; `blocks.md` keeps the 30 of the run at the pinned commit.
