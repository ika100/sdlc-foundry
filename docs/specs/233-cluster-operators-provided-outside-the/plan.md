---
spec_id: 233-cluster-operators-provided-outside-the
shape: platform
spec_hash: "f605e4f59315"
summary: A cluster repo declares operators and its secret store as provided outside the repo; render writes nothing for them, check counts them present at their stated version, bootstrap only checks their CRD
tasks:
  - id: t1
    title: External form in cluster.yaml and exception files, effective state, tree and --crds
    files:
      - templates/cluster-gitops/scripts/render.py
      - tests/cplat/test_cluster_125_render.py
    covers: [AC-233.1, AC-233.3, AC-233.6, AC-233.7]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Kept trees, the external record and the switch lines (UNMANAGED, WARNING)
    files:
      - templates/cluster-gitops/scripts/render.py
    covers: [AC-233.3, AC-233.5, AC-233.6, AC-233.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Check counts external operators, compares their version with the pin and names an external store; doctor ignores external entries
    files:
      - templates/cluster-gitops/scripts/check.py
      - scripts/cplat/doctor.py
    covers: [AC-233.2, AC-233.3, AC-233.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: Bootstrap checks each external operator's CRD once, before any change
    files:
      - templates/cluster-gitops/scripts/bootstrap.sh
    covers: [AC-233.4, AC-233.7]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t5
    title: Cluster guide section, cluster.yaml comments, ADR, changelog fragment and cluster plugin version
    files:
      - docs/CLUSTERS.md
      - docs/adr/README.md
      - docs/changelog.d/233-external-cluster-operators.added.md
      - templates/cluster-gitops/cluster.yaml.jinja
      - plugins/cluster/README.md
      - plugins/cluster/.claude-plugin/plugin.json
      - .claude-plugin/marketplace.json
    covers: [AC-233.8]
    parallel_safe: true
    depends_on: []
    done: true
human_steps:
  - 'After the release, in the owner''s cluster repo run /platform:update, add to clusters/home/cluster.yaml `operators: {cloudnative-pg: {external: "0.29.1"}, external-secrets: {external: "2.12.0"}}` and `secretStore: {name: platform-secrets, external: true}`, run `devbox run render` and `devbox run check`, and merge; then assign prod to home'
---

# Plan — 233 Cluster operators provided outside the cluster repo

The contract is in [design.md](design.md): the `cluster.yaml` form, error messages, output lines, `--crds`, `--effective`, `--render-cluster`, `external.yaml` and the bootstrap lines.

Levels:
- Level 1: t1 (`render.py` core) and t5 (docs). They share no file.
- Level 2: t2 (`render.py` kept trees and switch lines), t3 (`check.py`, `doctor.py`) and t4 (`bootstrap.sh`). All three build on t1's `c["external"]`, `effective_external()` and `--crds`, and they share no file.

## t1 — External form in cluster.yaml and exception files, effective state, tree and --crds

**Files:** templates/cluster-gitops/scripts/render.py, tests/cplat/test_cluster_125_render.py
**Covers:** AC-233.1, AC-233.3 (validation, the current-release tree and its store rule), AC-233.6 (the effective operators the promotion gate reads are only the rendered ones), AC-233.7
**Goal:** `cluster.yaml` and exception files accept the external form for operators and the secret store. Render validates it with design's messages, leaves external operators and an external store out of the cluster's tree, prints the `EXCEPTION:` lines, and `--crds`/`--effective` report the external state.

**Implementation notes:**
- `validate()`:
  - A shared entry is a string or a one-key mapping `{op: {...}}`. Rendered names go to `c["operators"]` (unchanged type) and external ones to `c["external"]` (`{op: version}`, in list order).
  - Check in design's order. Duplicates count across both forms.
  - The shared store check accepts external-secrets rendered or external.
- `parse_store()`: accept `external` (only `true`). Reject `provider` beside it. The unknown-key message lists `name, provider, external`. Return `{"name", "provider", "external"}`.
- Update the one assertion in `tests/cplat/test_cluster_125_render.py` (the `nme` case) to the new unknown-key message. That file belongs to an earlier spec: record the change with the test-diff approval.
- `read_cluster_dir()`:
  - An exception value is `true`, `false` or the external form. Other shapes keep today's message.
  - Repeat detection compares with the shared state (`true` / `false` / `external <v>`), with design's messages.
  - `ops_here` for the store check includes external operators.
- `effective_operators()` stays "rendered on this cluster": a shared rendered operator is dropped by an exception `false` or external. Add `effective_external(c, exc)`: shared external operators not overridden by an exception `true`/`false`, plus exception externals.
- `cluster_store()` returns the store only when external-secrets is rendered or external. Add `store_rendered(c, name)` per design's rule.
- `effective()`:
  - Per cluster: `external`, `store.external` (`provider: null` when external), and the exception lines of design. Bool exceptions keep today's text, with `(shared: external <v>)` when the shared state is external.
  - Top level: `external_lines`. The one-cluster branch fills `external` from `c["external"]`.
- `render_cluster()`: write `operators/secret-store.yaml` when `spec.get("store_rendered", "external-secrets" in operators)`. `render_files()` sends rendered operators, `store` (or `null` when external) and `store_rendered`.
- `main()`:
  - Plain render prints `EXCEPTION: ` + each `external_lines` entry before the per-cluster lines.
  - `--crds` appends `<op> <crd> external` lines for the cluster's external operators with a CRD.
- A repo without external declarations: identical files, output, `--crds` and `--render-cluster` result.

**Done when:** the AC-233.1 and AC-233.3 render tests pass for a one-cluster repo and for a repo with `clusters` on the current release (both the shared and the exception form, and every failure row). The AC-233.7 render tests pass. The cplat suite (`devbox run test`) stays green.

## t2 — Kept trees, the external record and the switch lines (UNMANAGED, WARNING)

**Files:** templates/cluster-gitops/scripts/render.py
**Covers:** AC-233.3 (a behind cluster's store), AC-233.5, AC-233.6 (a behind or promoted cluster's tree holds no external operator or store), AC-233.7
**Goal:** a behind cluster's tree follows the same external rules. Render writes `<tree>/external.yaml`, and it prints the `UNMANAGED:` line when a rendered operator becomes external and the `WARNING:` lines when an external operator becomes rendered or a rendered store becomes external.

**Implementation notes:**
- `fit_store(files, tree, rendered, store)` adds or removes `<tree>/operators/secret-store.yaml` (current `secret_store_docs(store)`) in a kept renderer's output. It updates the parsed `<tree>/kustomization.yaml` resources (append when added, drop when removed) and the `<tree>/operators/.gitkeep` rule. It is a no-op when the kept output already agrees.
- `render_files()`:
  - Apply `fit_store` after `run_kept` only.
  - For every cluster with an external operator or store, add `<tree>/external.yaml` (design's text, `system_render.dump`).
  - Then `with_extras` as today.
- Add `switch_lines(clusters, files)`, computed before `write()` from the on-disk tree:
  - `UNMANAGED:` when `<tree>/operators/<op>.yaml` is on disk, missing in `files`, and `<op>` is in the cluster's `external`.
  - The operator `WARNING:` when the on-disk `<tree>/external.yaml` lists `<op>` under `operators` and `files` holds `<tree>/operators/<op>.yaml`.
  - The store `WARNING:` when `<tree>/operators/secret-store.yaml` is on disk and the cluster's store is external.
- `main()` prints them after `MOVED:` and before the `UNMANAGED:` lines of extras. Exit 0.
- A behind cluster whose kept renderer predates `store_rendered` renders the same as one that has it. `/platform:update`'s release-again comparison still holds, because the current and the kept renderer give the same tree.
- A repo without external declarations: no `external.yaml`, no new line, `fit_store` changes nothing.

**Done when:** the AC-233.5 tests pass, and so do the AC-233.3 and AC-233.6 tests for a behind cluster (kept renderer) and after `/cluster:promote`. The AC-201.7 `--render-cluster` test and the cplat suite stay green.

## t3 — Check counts external operators, compares their version with the pin and names an external store; doctor ignores external entries

**Files:** templates/cluster-gitops/scripts/check.py, scripts/cplat/doctor.py
**Covers:** AC-233.2, AC-233.3 (check accepts the systems and names the store), AC-233.7
**Goal:** `devbox run check` treats an external operator as present on its cluster. It compares each stated version with the cluster's pin (silent, `WARNING:` or `ERROR:`) and names an external store in the `OK:` line of each system that reads secrets from it. Doctor's one-cluster path stops misreading external entries.

**Implementation notes:**
- `check_system()`: the operators present on a cluster are `cl["operators"] + list(cl["external"])`. In the one-cluster path `main()` passes `c["operators"] + list(c["external"])`.
- Version check per cluster and external operator, in effective order, printed after the header and extras lines and counted into `problems`, also for a repo with no systems:
  - The table is `system_render.OPERATORS` when the cluster's release is the repo's. Otherwise it is the `OPERATORS` of `.platform/releases/<x>/system_render.py`, loaded with `importlib.util.spec_from_file_location` under a unique module name.
  - The pin is `chart_version.removeprefix("v")`. An unreadable table gives design's "unreadable" `ERROR:`.
- Compare as design says: equal → nothing; same major.minor → `WARNING:`; otherwise, or pin `none` → `ERROR:` with the same text.
- `OK:` line suffix per design. It applies to environments that need external-secrets and run on a cluster whose `store.external` is true (cluster order, one entry per cluster). Without such a cluster the line is unchanged.
- `scripts/cplat/doctor.py` `check_cluster()` (no `clusters`): build `operators` from the string entries of `cluster.yaml` `operators` only. External mappings get no row and are not "unreadable". `check_clusters()` is unchanged, because `eff["operators"]` is already rendered only.

**Done when:** the AC-233.2 tests pass (equal, patch, minor/major, a behind cluster's kept table), as do the AC-233.3 check tests and the AC-233.7 check tests. The cplat check and doctor tests stay green.

## t4 — Bootstrap checks each external operator's CRD once, before any change

**Files:** templates/cluster-gitops/scripts/bootstrap.sh
**Covers:** AC-233.4, AC-233.7
**Goal:** bootstrap never applies, patches or deletes anything of an external operator or store. It checks each external operator's CRD once and stops, having changed nothing, when one is missing.

**Implementation notes:**
- Read `render.py --crds "$want"` once, right after the identity guard and before `github-creds` and `operators-root.yaml`.
- For each line with a third field `external`, run one `k get crd "$crd"`. Print design's "Found" line, or its `ERROR:` line on stderr and `exit 1`.
- The existing wait loop reads `op crd how` and skips lines where `how` is `external`. The rendered operators are applied and waited for as today (AC-201.6), with the same messages.
- Update the header comment: external operators are checked, never installed.

**Done when:** the AC-233.4 tests pass (fake kubectl records no apply, patch or delete for external operators or the store, and a missing CRD stops before `systems-root.yaml` with the one line). The AC-201.6 and spec-125 bootstrap tests stay green.

## t5 — Cluster guide section, cluster.yaml comments, ADR, changelog fragment and cluster plugin version

**Files:** docs/CLUSTERS.md, docs/adr/README.md (and the new ADR file `cplat adr add` writes), docs/changelog.d/233-external-cluster-operators.added.md, templates/cluster-gitops/cluster.yaml.jinja, plugins/cluster/README.md, plugins/cluster/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-233.8
**Goal:** the guide tells a cluster owner how to declare an operator or the secret store as provided outside the repo, and what each tool then does. An ADR records the decision, and the release note and plugin version carry the change.

**Implementation notes:**
- `docs/CLUSTERS.md`, new section "Operators and secret stores provided outside the repo" (after "Upgrading operators"):
  - Declare: the shared entry `- <op>: {external: "<x.y.z>"}`, the exception `operators.<op>: {external: "<x.y.z>"}`, and `secretStore: {name, external: true}`, shared or per cluster.
  - Quote the version. The store needs external-secrets rendered or external.
  - Check: the stated version is compared with the chart version the platform pins for that cluster's release. Equal is silent, a patch difference warns, a minor or major difference fails. The stated version is your word: nothing reads the running cluster.
  - Bootstrap checks only that the CRD exists. Bootstrap, promotion and `/platform:update` never install, change or remove an external operator or store.
- Further subsections of that section:
  - Switching a rendered operator to external deletes only `operator-<op>` (the `UNMANAGED:` line). Remove velero's `resources-finalizer.argocd.argoproj.io` with `kubectl patch` first.
  - Switching back: remove the outside installation first (the `WARNING:` line).
  - Switching a rendered store to external: Argo CD deletes the rendered store, so create the outside one first.
- Subsection "Why not hand a k3s HelmChart over": deleting the HelmChart runs `helm uninstall`. That removes the chart's CRDs (cloudnative-pg: every `Cluster` and its volumes), so keep it external. The later handover is manual: point to spec 146's procedure and `scripts/operator-handover.sh`.
- `templates/cluster-gitops/cluster.yaml.jinja`: the `operators` comment names the form `- <op>: {external: "<x.y.z>"}`, and the `secretStore` comment names `external: true` (no `provider` with it). Both rendered branches.
- ADR: `cplat adr add cluster-operators-provided-outside-the-repo --decision "A cluster repo may declare an operator or its secret store as provided outside the repo; render writes nothing for it, check counts it present at its stated version, and no platform tool installs, changes or removes it"`. Fill Context (k3s HelmCharts, the uninstall risk), Decision (three states, chart-version pin, `external.yaml`, bootstrap CRD check) and Consequences (velero finalizer, the manual handover). Link ADR-060 and ADR-114.
- Changelog fragment (`added`, not BREAKING): a bold summary, plus one line that a repo declaring nothing external renders as before.
- `plugins/cluster/README.md`: one sentence with a link to the guide section. Bump `plugins/cluster` from 1.7.0 to 1.8.0 in `plugin.json` and `marketplace.json`.

**Done when:** the AC-233.8 tests pass. `cplat platform rules check`, the Markdown link check, `devbox run validate` and `scripts/release-check.py rows` pass.
