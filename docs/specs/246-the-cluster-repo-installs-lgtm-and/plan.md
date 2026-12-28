---
spec_id: 246-the-cluster-repo-installs-lgtm-and
shape: platform
spec_hash: "fe9e48d8e7e3"
summary: A cluster repo lists lgtm like any operator (rendered or external), renders the system render's LGTM stack as operator-lgtm, and its check fails for an environment with ui lgtm on a cluster without it
tasks:
  - id: t1
    title: Shared LGTM rule and a path parameter for the LGTM application in the system renderer
    files:
      - templates/gitops-app/scripts/render.py
      - templates/cluster-gitops/scripts/system_render.py
    covers: [AC-246.1, AC-246.4, AC-246.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: Cluster render accepts lgtm, renders operator-lgtm and its manifests, skips it in --crds
    files:
      - templates/cluster-gitops/scripts/render.py
      - tests/cplat/test_cluster_125_render.py
      - tests/cplat/test_201_render.py
      - tests/cplat/test_cluster_233_external.py
    covers: [AC-246.1, AC-246.2, AC-246.5, AC-246.6]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t3
    title: Cluster check needs lgtm per environment with ui lgtm and compares an external lgtm's version
    files:
      - templates/cluster-gitops/scripts/check.py
    covers: [AC-246.3, AC-246.4, AC-246.5, AC-246.6]
    parallel_safe: true
    depends_on: [t1, t2]
    done: true
  - id: t4
    title: Doctor rows and cluster new accept lgtm in a cluster repo
    files:
      - scripts/cplat/doctor.py
      - scripts/cplat/clusterrepo.py
      - tests/cplat/test_doctor_cluster_lgtm.py
    covers: [AC-246.1]
    parallel_safe: true
    depends_on: [t2]
    done: true
  - id: t5
    title: Cluster guide, upgrades guide, cluster.yaml comment, changelog fragment and cluster plugin version
    files:
      - docs/CLUSTERS.md
      - docs/UPGRADES.md
      - templates/cluster-gitops/cluster.yaml.jinja
      - tests/cplat/test_227_delivery.py
      - docs/changelog.d/246-cluster-repo-installs-lgtm.added.md
      - plugins/cluster/README.md
      - plugins/cluster/.claude-plugin/plugin.json
      - .claude-plugin/marketplace.json
    covers: [AC-246.7]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 246 The cluster repo installs LGTM and checks who needs it

The contract is in [design.md](design.md). Levels: t1, t4, t5 → t2 → t3.

## t1 — Shared LGTM rule and a path parameter for the LGTM application in the system renderer

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py
**Covers:** AC-246.1, AC-246.4, AC-246.6
**Goal:** the system renderer exposes the one rule for "this environment needs LGTM", the pinned LGTM version, and an LGTM application whose source path the caller chooses, without changing any system repo's rendered tree.

**Implementation notes:**
- Add `needs_lgtm(cfg, env) -> bool` (design, Contract) next to `property_operators`, and make `property_operators` call it in place of its inline `ui == "lgtm"` test (keep the "a component runs there" gate before it).
- Add `lgtm_version() -> str`: the tag of `LGTM_IMAGE` (`split("@")[0].rsplit(":", 1)[-1]`).
- `lgtm_application(repo, server, path="operators/lgtm")`: only `spec.source.path` takes the parameter; `operator_files` keeps calling it without one.
- Edit `templates/gitops-app/scripts/render.py` only, then run `uv run scripts/sync-template-copies.py` so `system_render.py` is byte-equal (spec 125's copy rule).

**Done when:** the existing system render tests pass unchanged (a system's tree is identical, AC-246.6), `uv run scripts/sync-template-copies.py --check` passes, and the AC-246.4 tests of the rule pass once t3 lands.

## t2 — Cluster render accepts lgtm, renders operator-lgtm and its manifests, skips it in --crds

**Files:** templates/cluster-gitops/scripts/render.py, tests/cplat/test_cluster_125_render.py, tests/cplat/test_201_render.py, tests/cplat/test_cluster_233_external.py
**Covers:** AC-246.1, AC-246.2, AC-246.5, AC-246.6
**Goal:** `lgtm` is a valid operator name in `cluster.yaml` and in the exception files, rendered as the design's files or declared external, and bootstrap never waits for or checks a CRD for it.

**Implementation notes:**
- One constant for the allowed names: `sorted([*system_render.OPERATORS, "lgtm"])`; use it for membership and for the `allowed:` text in `validate` and `read_cluster_dir`.
- `render_cluster`: for `op == "lgtm"` write `<tree>/operators/lgtm.yaml` (`system_render.lgtm_application(repo_url, server, f"{tree}/operators/lgtm")`) and each of `system_render.lgtm_manifests()` under `<tree>/operators/lgtm/`; add only `operators/lgtm.yaml` to the kustomization's resources, at the operator's list position. Other operators keep `operator_application`.
- `--crds`: look the CRD up as `system_render.OPERATORS.get(op, {}).get("crd")`, for rendered and external operators, so `lgtm` is never printed.
- `render_files`: when `run_kept` raises for a cluster whose operators contain `lgtm` and the kept renderer's error names `lgtm`, raise the design's kept-renderer line instead (file `clusters/<name>/release.yaml`).
- External `lgtm` needs no new code beyond the name check (`effective_external`, `external_record`, `switch_lines`, the extras taken names already work per name); confirm in a test of your own if the acceptance tests do not.
- Update the module docstring's tree list with `rendered/operators/lgtm.yaml` and `rendered/operators/lgtm/`.
- The three older test helpers that build the `allowed:` text from `OPERATORS` (`allowed_operators()` in test_cluster_125_render.py and test_201_render.py, `allowed()` in test_cluster_233_external.py) add `lgtm` to the sorted list.
- `bootstrap.sh` and `cluster-up.sh` stay unchanged (A3).

**Done when:** the AC-246.1, AC-246.2 (render and `--crds` part), AC-246.5 (render and bootstrap part) and AC-246.6 (render part) acceptance tests pass, and the existing cluster render, 201 and 233 tests pass.

## t3 — Cluster check needs lgtm per environment with ui lgtm and compares an external lgtm's version

**Files:** templates/cluster-gitops/scripts/check.py
**Covers:** AC-246.3, AC-246.4, AC-246.5, AC-246.6
**Goal:** `devbox run check` fails with one line per environment that asks for `ui: lgtm` on a cluster that neither lists nor declares `lgtm` external, and warns or fails on an external `lgtm` whose version differs from the pin.

**Implementation notes:**
- `needs()`: add `lgtm` to an environment's set when `sr.needs_lgtm(cfg, env)`. The existing per-cluster comparison and both error formats then produce the AC-246.3 lines; the `OK:` line lists `lgtm` through `wanted`.
- `version_lines`: the pin of `lgtm` is the tag of the cluster release's `LGTM_IMAGE` (`sr.lgtm_version()` for the repo's release; for a kept release read `LGTM_IMAGE` from the kept module, pin `none` when it lacks one); other operators keep `chart_version`. Keep `load_table`'s "None when unreadable" meaning, so the existing 233 fake kept modules still work.
- No other line changes: a repo without `lgtm` and without `ui: lgtm` prints exactly what it printed before (AC-246.6).

**Done when:** the AC-246.3, AC-246.4 and AC-246.5 (check part) acceptance tests pass, and the existing cluster check, 201 check and 233 tests pass.

## t4 — Doctor rows and cluster new accept lgtm in a cluster repo

**Files:** scripts/cplat/doctor.py, scripts/cplat/clusterrepo.py, tests/cplat/test_doctor_cluster_lgtm.py
**Covers:** AC-246.1
**Goal:** a cluster repo that lists `lgtm` gets a real doctor row for it instead of "cluster.yaml unreadable" or "versions unreadable", and `/cluster:new --operators` accepts the name the render accepts.

**Implementation notes:**
- Build the cluster's expected table as the module's `OPERATORS` plus an `lgtm` entry from that module's `LGTM_IMAGE` (shape of `_lgtm_operator()`: `operator_version` = tag, `selector` = `app=lgtm`, `chart` = `lgtm`); use it in `check_cluster` (single cluster) and in `_expected_operators` (current and kept release).
- `clusterrepo._properties`: the known names are `sorted([*versions.current()[1], "lgtm"])`.
- Unit tests in `tests/cplat/test_doctor_cluster_lgtm.py` with a faked `run` / kubectl: the `lgtm` row is OK, missing or outdated as for other operators, in both the single-cluster and the `clusters` path; `--operators lgtm` passes `_properties`.

**Done when:** the new unit tests and the existing doctor and cluster command tests pass.

## t5 — Cluster guide, upgrades guide, cluster.yaml comment, changelog fragment and cluster plugin version

**Files:** docs/CLUSTERS.md, docs/UPGRADES.md, templates/cluster-gitops/cluster.yaml.jinja, tests/cplat/test_227_delivery.py, docs/changelog.d/246-cluster-repo-installs-lgtm.added.md, plugins/cluster/README.md, plugins/cluster/.claude-plugin/plugin.json, .claude-plugin/marketplace.json
**Covers:** AC-246.7
**Goal:** a person reading the template and the guide learns that `lgtm` is an allowed operator, how to list it or declare it external, who needs it, how to replace an LGTM extra, and the Grafana exposure warning.

**Implementation notes:**
- `cluster.yaml.jinja`: the `operators` comment lists the allowed names including `lgtm` (all names of the versions table plus `lgtm`, or say "the versions table plus lgtm").
- `docs/CLUSTERS.md`, "Upgrading operators": replace the sentence that a cluster repo never installs `lgtm`. Say: list `lgtm` in `operators` (or per cluster in the exception file); declare it external with `- lgtm: {external: "<x.y.z>"}` (compared with the pinned image tag); a registered system needs it on the cluster of every environment with `observability: {ui: lgtm}`, and the check fails otherwise.
- Add the warning: anyone who reaches the cluster's Gateway with the Host header `grafana.localhost` reaches Grafana, which takes logins without real credentials; on a shared or public cluster declare LGTM external instead.
- "Extras": replace the line about a system's own LGTM with the move from an LGTM extra to the listed operator: an extra named `operator-lgtm` is refused once `lgtm` is listed, and an extra using the names `lgtm` / `grafana` or the namespace `observability` fights the listed stack; steps: remove the extra (its resources stay, `UNMANAGED:` line), delete its objects by hand, then list `lgtm`, render and merge (or adopt the running stack by listing `lgtm` with the same names).
- `docs/UPGRADES.md`: the sentence "A cluster repo does not install `lgtm`." now points to the cluster guide's way of listing it.
- `tests/cplat/test_227_delivery.py`: retire `test_ac_227_8_the_lgtm_sentence_says_a_platform_operator`; it pins the sentence this spec removes (the spec's notes: not an active criterion any more).
- Changelog fragment per `docs/changelog.d/README.md`; `plugins/cluster/README.md` names LGTM among what the cluster repo can install; minor bump of the `cluster` plugin in its `plugin.json` and in `marketplace.json`.
- Run `cplat platform rules check` is not needed (no prompt changes); run the docs checks the repo's `devbox run quality` runs on these pages.

**Done when:** the AC-246.7 acceptance tests pass, `devbox run validate` passes and the docs checks pass.
