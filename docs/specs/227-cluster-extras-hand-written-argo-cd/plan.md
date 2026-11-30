---
spec_id: 227-cluster-extras-hand-written-argo-cd
shape: platform
spec_hash: "c47039b78cb3"
summary: Hand-written Argo CD applications per cluster (extras) in a cluster repo, synced by a sticky platform-extras root; the generated tree moves to rendered/
tasks:
  - id: t1
    title: Move the generated tree from cluster/ to rendered/
    files:
      - templates/cluster-gitops/scripts/render.py
      - templates/cluster-gitops/scripts/bootstrap.sh
      - templates/cluster-gitops/scripts/local-cluster.sh
      - templates/gitops-app/scripts/local-cluster.sh
      - templates/cluster-gitops/cluster/kustomization.yaml
      - templates/cluster-gitops/cluster/operators-root.yaml.jinja
      - templates/cluster-gitops/cluster/systems-root.yaml.jinja
      - templates/cluster-gitops/cluster/operators/.gitkeep
      - templates/cluster-gitops/cluster/systems/.gitkeep
      - templates/cluster-gitops/rendered/kustomization.yaml
      - templates/cluster-gitops/rendered/operators-root.yaml.jinja
      - templates/cluster-gitops/rendered/systems-root.yaml.jinja
      - templates/cluster-gitops/rendered/operators/.gitkeep
      - templates/cluster-gitops/rendered/systems/.gitkeep
      - templates/cluster-gitops/copier.yml
      - templates/cluster-gitops/devbox.json
      - scripts/detect-shape.sh
      - scripts/test-detect-shape.sh
      - shapes.yml
      - .github/workflows/ci.yml
      - scripts/cplat/update.py
      - scripts/cplat/clusterpromote.py
      - scripts/cplat/clusterrepo.py
      - scripts/cplat/doctor.py
      - tests/cplat/cluster_fixtures.py
      - tests/cplat/support_201.py
      - tests/cplat/gates130_support.py
      - tests/cplat/test_130_empty_gates.py
      - tests/cplat/test_cluster_125_render.py
      - tests/cplat/test_cluster_125_bootstrap.py
      - tests/cplat/test_cluster_125_cmds.py
      - tests/cplat/test_cluster_125_delivery.py
      - tests/cplat/test_201_render.py
      - tests/cplat/test_201_update.py
      - tests/cplat/test_201_promote.py
      - tests/cplat/test_201_bootstrap.py
      - tests/cplat/test_broker_119_cmds.py
      - tests/cplat/test_scale_120_cmds.py
      - tests/e2e/cluster.sh
      - tests/e2e/clusters.sh
    covers: [AC-227.9, AC-227.1, AC-227.6]
    parallel_safe: false
    depends_on: []
    done: true
  - id: t2
    title: Validate, carry and list each cluster's extras (render and check)
    files:
      - templates/cluster-gitops/scripts/render.py
      - templates/cluster-gitops/scripts/check.py
    covers: [AC-227.1, AC-227.2, AC-227.3, AC-227.4, AC-227.5, AC-227.6, AC-227.7]
    parallel_safe: false
    depends_on: [t1]
    done: true
  - id: t3
    title: Doctor lists each cluster's extras with their sync and health state
    files:
      - scripts/cplat/doctor.py
    covers: [AC-227.7]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t4
    title: Cluster guide section on extras, ADR, changelog fragment and cluster plugin version
    files:
      - docs/CLUSTERS.md
      - docs/adr/README.md
      - docs/changelog.d/227-cluster-extras.added.md
      - templates/cluster-gitops/CLAUDE.md.jinja
      - templates/cluster-gitops/README.md.jinja
      - templates/cluster-gitops/cluster.yaml.jinja
      - plugins/cluster/README.md
      - plugins/cluster/.claude-plugin/plugin.json
      - .claude-plugin/marketplace.json
    covers: [AC-227.8, AC-227.4]
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - After the release, run `KUBE_CONTEXT=<ctx> REPO_TOKEN=<token> devbox run bootstrap [<cluster>]` once per bootstrapped cluster right after merging the /platform:update PR of each cluster repo; until then its roots point at the removed cluster/ path and Argo CD syncs nothing (it prunes nothing either)
---

# Plan — 227 Cluster extras

The contract (layout, the `platform-extras` root, problem lines, output lines, doctor rows) is in [design.md](design.md).

Levels:
- Level 1: t1, the rename; it touches every reader of the tree, so it runs alone. t4, the docs, runs beside it with no shared file.
- Level 2: t2, the extras in `render.py` and `check.py`.
- Level 3: t3, the doctor.

## t1 — Move the generated tree from cluster/ to rendered/

**Files:** templates/cluster-gitops/scripts/render.py, templates/cluster-gitops/scripts/bootstrap.sh, both `local-cluster.sh`, the template tree `templates/cluster-gitops/cluster/**` → `templates/cluster-gitops/rendered/**`, templates/cluster-gitops/copier.yml, templates/cluster-gitops/devbox.json, scripts/detect-shape.sh, scripts/test-detect-shape.sh, shapes.yml, .github/workflows/ci.yml, scripts/cplat/{update,clusterpromote,clusterrepo,doctor}.py, the existing tests that name the tree's paths
**Covers:** AC-227.9, AC-227.1 (the rendered tree; `/platform:update` leaves extras directories alone), AC-227.6 (promotion stages only the release file, the cluster's tree and `.platform/`)
**Goal:** every tool writes and reads the generated tree under `rendered/` (`rendered/<c>/` with `clusters`). A render removes an old `cluster/`, `render-check` fails while `cluster/` exists, and `/platform:update` does the move in its one commit and names it in one line. A cluster bootstrapped before keeps running after one more bootstrap.

**Implementation notes:**
- `render.py`:
  - The tree root is `rendered`, in `effective()` (`tree`), `diff()`/`write()` (stale files and empty directories under both `rendered/` and `cluster/`), `on_disk()` (read `rendered/`, fall back to `cluster/`) and the module docstring.
  - `--check` adds the `cluster/` line of design "The move".
  - The kept renderer gets `"tree": "rendered/<c>"` through the unchanged spec JSON.
- Template tree: `git mv` `cluster/` to `rendered/` (paths `rendered/operators`, `rendered/systems` in the two root templates). `copier.yml`: `_skip_if_exists` keeps `cluster/**` and adds `rendered/**` and `extras/**`, and the comments and the `_tasks` comment name `rendered/`. `devbox.json` validate hint: `rendered/kustomization.yaml`.
- `bootstrap.sh`: the identity guard of design "The move" (four path forms); the header comment names `rendered/<name>/`.
- `local-cluster.sh` (both copies identical): the Postgres pre-pull also checks `rendered/operators/cloudnative-pg.yaml` and `rendered/*/operators/cloudnative-pg.yaml`. Keep the `cluster/` test.
- `detect-shape.sh`: sniff `cluster.yaml` plus any of `rendered/operators-root.yaml`, `rendered/*/operators-root.yaml`, `cluster/operators-root.yaml`. Add a `rendered` case to `test-detect-shape.sh`, and list both markers in `shapes.yml` `cluster-gitops.detection.sniff`.
- `.github/workflows/ci.yml`: the cluster smoke step builds `/tmp/test-cluster/rendered` (step name too).
- `update.py`:
  - `rerender_cluster` snapshots `("cluster", "rendered")`.
  - `release_unused_clusters` uses `rendered/<c>`.
  - The will-do and did texts name `rendered/`.
  - When `cluster/` existed before the re-render, add the one move line of design "The move".
- `clusterpromote.py`: `_stage` adds `clusters/<c>/release.yaml` (not the whole `clusters/<c>`), `rendered` and a tracked legacy `cluster` (`git add -A --` to stage deletions), and `.platform`. The dry-run and body texts name `rendered/<c>/`.
- `clusterrepo.py`: `_pr` stages `cluster.yaml` plus whichever of `rendered`/`cluster` exists or is tracked; the texts name `rendered/`. Branch names `cluster/<change>` stay.
- `doctor.py` `_effective_clusters`: accept trees under `rendered/` as well as `cluster/`.
- Tests of earlier specs: change only the generated-tree paths (`cluster/...` → `rendered/...`, the validate hint in `gates130_support.py`, the sniff comment). Keep the branch names `cluster/promote-*`, `cluster/add-*`. Where the testers of this spec already rewrote a file, leave it to them. These are expected test changes of the rename: record them with the test-diff approval.

**Done when:** the AC-227.9 tests pass (render writes `rendered/`, removes `cluster/`, render-check fails beside `cluster/`, update moves and names it, a behind cluster's kept renderer writes `rendered/<c>/`, bootstrap after the move reuses the same child applications). The cplat suite (`devbox run test`), `bash scripts/test-detect-shape.sh` and `scripts/shapes.py check` also pass. The AC-227.6 tests that need extras pass after t2.

## t2 — Validate, carry and list each cluster's extras (render and check)

**Files:** templates/cluster-gitops/scripts/render.py, templates/cluster-gitops/scripts/check.py
**Covers:** AC-227.1, AC-227.2, AC-227.3, AC-227.4 (the copied document is unchanged and finalizer-free), AC-227.5, AC-227.6 (extras do not change with the release), AC-227.7 (render and check)
**Goal:** a cluster repo keeps `Application` documents in `extras/` (one cluster) or `clusters/<c>/extras/`. Render checks them, copies them into the cluster's tree beside a sticky `platform-extras` root, prints `UNMANAGED:` for a removed one and `EXTRAS:` per cluster, and never touches the hand-edited directory.

**Implementation notes:**
- `read_extras(c, eff)` per design: the extras directory of each cluster, the files directly in it (`.yaml`/`.yml`), a recursive YAML/Secret scan of subfolders, and the problems in the table's rules and line format. The reserved names come from `eff` (that cluster's effective operators and systems).
- Fail a top-level `extras/` in a repo with `clusters` (the "misplaced" row).
- `with_extras(files, cl, extras, repo_url, rooted)`:
  - Add `<tree>/operators/platform-extras.yaml` (design's document) and drop `<tree>/operators/.gitkeep`.
  - Copy each file byte for byte to `<tree>/extras/<file>`, or write `<tree>/extras/.gitkeep` when there is none.
  - Append `operators/platform-extras.yaml` and `extras/<file>` (sorted) to the parsed `<tree>/kustomization.yaml` and dump it again with `system_render.dump`.
  - `rooted` = the extras directory exists or `<tree>/operators/platform-extras.yaml` is on disk.
- `render_files()` applies `with_extras` after both `render_cluster` and `run_kept`. Leave `render_cluster` and `--render-cluster` version 1 unchanged.
- `main()`:
  - Validate extras before any write, for plain render and `--check`. With problems, print every `ERROR:` line on stderr and exit 1.
  - Plain render then prints `UNMANAGED:` lines: Application names in the on-disk `<tree>/extras/*` that the new files no longer hold, for clusters still listed, computed before `write()`.
  - Then the `EXTRAS:` lines, only when some cluster is rooted.
- `check.py`: after `render.effective(c)`, call `render.read_extras`. Print the problems as `ERROR:` lines on stdout and count them into `problems`. Print the `EXTRAS:` lines under the same condition. A repo with no systems but extras problems ends with `FAILED: <n> problem(s)` and exit 1. `--urls` ignores extras.
- Unchanged input changes no file. A repo without extras gets no new file and no new output line.

**Done when:** the AC-227.1 to AC-227.3, AC-227.5 and AC-227.7 render/check tests pass, the AC-227.2 tests pass for a one-cluster repo, a repo with `clusters` and a behind cluster, and the AC-227.6 promote tests with extras pass. The cplat suite stays green.

## t3 — Doctor lists each cluster's extras with their sync and health state

**Files:** scripts/cplat/doctor.py
**Covers:** AC-227.7 (doctor)
**Goal:** `/platform:doctor` in a cluster repo shows, per reachable cluster, every extra with its sync and health, and warns once per case: missing, not `Synced Healthy`, or also managed by another Argo CD application.

**Implementation notes:**
- Expected extras: the `metadata.name` of each `kind: Application` document in `<tree>/extras/*.yaml|*.yml`.
  - Multi-cluster repo: `<tree>` comes from `eff`.
  - One-cluster repo: `rendered`, only when `rendered/operators/platform-extras.yaml` exists.
  - No extras root: no extras rows.
- One `kubectl --context <ctx> -n argocd get applications -o json` per cluster, through the existing `run` helper with a timeout. Build the rows of design "Doctor rows" from it: the state from `.status.sync.status`/`.status.health.status`, and second managers from the other applications' `.status.resources`.
- `check_clusters`: add the extras rows after `_cluster_system_rows` for each reachable cluster. An unreachable cluster keeps its one AC-201.10 warning.
- `check_cluster` (repo without `clusters`): the same rows with the current context, plus the one "cannot read" warning when kubectl fails.

**Done when:** the AC-227.7 doctor tests pass (fake kubectl). The cplat doctor tests stay green.

## t4 — Cluster guide section on extras, ADR, changelog fragment and cluster plugin version

**Files:** docs/CLUSTERS.md, docs/adr/README.md (and the new ADR file `cplat adr add` writes), docs/changelog.d/227-cluster-extras.added.md, templates/cluster-gitops/{CLAUDE.md,README.md,cluster.yaml}.jinja, plugins/cluster/README.md, plugins/cluster/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-227.8, AC-227.4 (the guide's adoption steps)
**Goal:** the guide tells a cluster owner where extras live, what fails the render, how to adopt a running application in place, what removing one leaves behind, and that promotion does not carry them. An ADR records the decision, and the release notes and plugin version carry the change.

**Implementation notes:**
- `docs/CLUSTERS.md`:
  - Replace `cluster/` with `rendered/` throughout.
  - The `lgtm` sentence becomes: a cluster repo never installs `lgtm` as a platform operator (an LGTM you run yourself can be an extra).
  - New section "Extras", with these parts:
    - Where they live: the layout table of the design. Subfolders are referenced by their hand-edited path.
    - What fails the render: the rules, briefly. Secrets come only through `ExternalSecret` from the cluster's secret store.
    - A9/A10: any source Argo CD reaches without new credentials; project `default` or any existing project.
    - Give extras a `syncPolicy.retry`.
    - An LGTM extra beside a system's `property_operators: install` LGTM needs other names and namespaces.
- Subsection "Adopt a running application", in this order:
  1. In the old owner's repo, remove `resources-finalizer.argocd.argoproj.io*` from the Application and add the annotation `argocd.argoproj.io/sync-options: Prune=false`. Merge, wait for the sync, and check that `kubectl -n argocd get application <name> -o jsonpath='{.metadata.finalizers}'` is empty. A hand-applied Application: `kubectl patch` the finalizer away.
  2. Take the document out of the old owner's repo and merge. The Application stays, unmanaged.
  3. Put the same document, without the finalizer and without the `Prune=false` annotation, into the cluster's extras. Run `devbox run render` and merge.
  4. Check with `/platform:doctor`: `Synced Healthy`, no second manager.

  Say why the order rules out a delete cascade.
- Subsection "Remove an extra": merging deletes only the `Application`. Explain the `UNMANAGED:` line and how to delete what stays (`kubectl delete` of the namespaces and resources it created).
- Subsection on promotion: it does not carry extras. Upgrade an extra on the first cluster by editing that cluster's extras, then the next cluster's in its own PR.
- Subsection on the move to `rendered/`: run bootstrap once per cluster after merging the update. Nothing is pruned in between.
- ADR: `cplat adr add cluster-repo-extras-and-the-rendered-tree --decision "A cluster repo holds hand-written Argo CD applications per cluster (extras) beside its generated tree rendered/, synced by a platform-extras root; promotion leaves them alone"`. Then fill Context, Decision (extras per cluster; root, prune and no-finalizer; promotion; `rendered/` and the bootstrap step after the move) and Consequences. Link ADR-060 and ADR-114.
- Template texts (`CLAUDE.md.jinja`, `README.md.jinja`, `cluster.yaml.jinja`): `rendered/` instead of `cluster/`, and the hand-edited extras directories in the layout and the "only hand-edited files" sentences.
- Changelog fragment (`added`): a bold summary of extras plus the `rendered/` move. Include an `**Action:**` line: run `/platform:update`, merge, then `devbox run bootstrap <cluster>` once per cluster. Not marked BREAKING.
- `plugins/cluster/README.md`: one paragraph on extras with a link to the guide. Bump `plugins/cluster` to 1.7.0 in `plugin.json` and `marketplace.json`.

**Done when:** the AC-227.8 tests pass, and `cplat platform rules check`, the Markdown link check and `scripts/release-check.py rows` pass.
