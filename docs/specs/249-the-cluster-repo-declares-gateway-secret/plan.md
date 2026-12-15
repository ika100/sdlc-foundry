---
spec_id: 249-the-cluster-repo-declares-gateway-secret
shape: platform
spec_hash: 521f86363102
summary: "cluster.yaml (and each cluster's exception file) declares gateway and pullSecret next to secretStore; the gateway is recorded in external.yaml and checked against every listed system's gateway and secret store per environment that uses them; the pull secret is one ClusterExternalSecret over the namespace label the system render now sets (managed-by=gitops-app via managedNamespaceMetadata), plus a stdlib reconciler that attaches it to default ServiceAccounts and never touches hand-made Secrets; cluster-up writes the token only into the local store; /cluster:new takes --gateway/--pull-secret/--pull-registry; doctor lists hand-made pull secrets; a breaking changelog fragment kind; guide."
tasks:
  - id: t1
    title: pull_secret.py — the pull-secret manifests (ClusterExternalSecret, RBAC, Sync hook Job, CronJob) and the reconciler script
    files: [templates/cluster-gitops/scripts/pull_secret.py, tests/cplat/test_pull_secret_reconcile.py]
    covers: [AC-249.5, AC-249.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: system render labels its environment namespaces (managedNamespaceMetadata) and gives kustomize externals their namespace as destination
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/zz_gen228.json, scripts/upgrade-render-check.py, tests/cplat/test_namespace_label_render.py]
    covers: [AC-249.5]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t3
    title: cluster render — gateway and pullSecret keys and exceptions, validation, effective data, EXCEPTION lines, external.yaml gateway, pull-secret files, --pull-secret
    files: [templates/cluster-gitops/scripts/render.py, tests/cplat/test_cluster_125_render.py, tests/cplat/test_227_problems.py, tests/cplat/test_227_layout.py, tests/cplat/test_201_render.py, tests/cplat/support_201.py]
    covers: [AC-249.1, AC-249.4, AC-249.5, AC-249.8]
    parallel_safe: true
    depends_on: [t1]
    done: true
  - id: t4
    title: cluster check compares each system's gateway and secret store with its cluster's per environment
    files: [templates/cluster-gitops/scripts/check.py]
    covers: [AC-249.3, AC-249.4, AC-249.8]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t5
    title: cluster-up makes no pull secret by hand and writes the token into the default local store
    files: [templates/cluster-gitops/scripts/cluster-up.sh, tests/cplat/test_cluster_125_bootstrap.py]
    covers: [AC-249.7]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t6
    title: /cluster:new takes --gateway, --pull-secret and --pull-registry; template cluster.yaml and docs; cluster plugin 1.9.0
    files: [scripts/cplat/clusterrepo.py, templates/cluster-gitops/copier.yml, templates/cluster-gitops/cluster.yaml.jinja, templates/cluster-gitops/CLAUDE.md.jinja, templates/cluster-gitops/README.md.jinja, plugins/cluster/commands/new.md, plugins/cluster/README.md, plugins/cluster/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/cluster/commands/new.yml, docs/rules/register.yml]
    covers: [AC-249.2]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t7
    title: doctor lists the pull secret per cluster and each namespace with a hand-made one
    files: [scripts/cplat/doctor.py, tests/cplat/test_doctor_pull_secret.py]
    covers: [AC-249.6]
    parallel_safe: true
    depends_on: [t3]
    done: true
  - id: t8
    title: e2e — the pull secret reaches the system namespaces, leaves a hand-made one alone and goes away again (clusters.sh)
    files: [tests/e2e/clusters.sh]
    covers: [AC-249.5, AC-249.6]
    parallel_safe: true
    depends_on: [t1, t2, t3, t5]
    done: true
  - id: t9
    title: changelog fragments of kind breaking, released as a BREAKING section
    files: [scripts/cplat/platrelease_changelog.py, scripts/cplat/house_rules.py, docs/changelog.d/README.md, CONTRIBUTING.md, CLAUDE.md, .github/PULL_REQUEST_TEMPLATE.md, tests/cplat/test_changelog_fragments_132.py, tests/cplat/test_150_pr_check.py]
    covers: [AC-249.9]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t10
    title: cluster guide (gateway, pullSecret, credential, check lines, hand-made pull secrets, extras) and the BREAKING fragment
    files: [docs/CLUSTERS.md, docs/changelog.d/249-cluster-gateway-pull-secret.breaking.md]
    covers: [AC-249.9]
    parallel_safe: true
    depends_on: [t9]
    done: true
---

# Plan — 249 The cluster repo declares gateway, secret store, pull secret

Levels: t1, t2, t9 → t3, t10 → t4, t5, t6, t7 → t8. The contract is in [design.md](design.md). The section numbers below (§) point to it.

## t1 — pull_secret.py

**Files:** templates/cluster-gitops/scripts/pull_secret.py, tests/cplat/test_pull_secret_reconcile.py
**Covers:** AC-249.5, AC-249.6
**Goal:** a standalone module that returns the pull-secret manifests of one cluster and holds the reconciler script (§3). It has no import of `render.py`, and the image comes in as a parameter.

**Implementation notes:**
- Constants and the `manifests(pull, store, image)` signature are exactly as in §3. The documents come in that order, with those waves and annotations.
- The `.dockerconfigjson` template carries `auth` only, with no `password` field (design decision). The template text is a plain string, because the cluster render dumps it with `system_render.dump`.
- `SCRIPT` is stdlib Python: `reconcile(api, name, registry)` holds the logic, and `main()` reads the token and CA from `/var/run/secrets/kubernetes.io/serviceaccount` and `NAME`/`REGISTRY` from the environment. Secrets are read as metadata only. The script never prints Secret data.
- Unit tests `exec` `SCRIPT` and drive `reconcile` with a fake `api`. Cover: conflict labelling and its annotation, clearing the label, attaching to `default` while keeping other entries, recycling only controller-owned pods waiting on `<registry>`, one error not stopping the run (exit code 1), and no Secret data ever requested.

**Done when:** the unit tests pass, and `manifests()` output loads with `yaml.safe_load_all` after `system_render.dump`.

## t2 — system render labels its namespaces

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, tests/cplat/zz_gen228.json, scripts/upgrade-render-check.py, tests/cplat/test_namespace_label_render.py
**Covers:** AC-249.5
**Goal:** every environment namespace a system deploys to, including each kustomize or helm external component's namespace, carries `app.kubernetes.io/managed-by: gitops-app` through Argo CD (design decision 3).

**Implementation notes:**
- Add `NS_METADATA = {"labels": {"app.kubernetes.io/managed-by": "gitops-app"}}`. Set `syncPolicy.managedNamespaceMetadata` on the component, addons, addons-config and policies ApplicationSet templates and on the helm external `application.yaml`. Leave out backup and engine.
- Component ApplicationSet elements become `{"name": <c>, "namespace": <ns>}`, and the template destination becomes `"{{namespace}}"`. `<ns>` is `external_namespace(app, s, env)` when `s` is a kustomize external whose namespace is set (`external_namespace_set`), else `f"{app}-{env}"`. The split-form `applicationset-<env>.yaml` follows, because it copies the documents.
- Copy the result byte for byte to `templates/cluster-gitops/scripts/system_render.py` (`test_201_system_split` checks this).
- Regenerate `tests/cplat/zz_gen228.json` from the new renderer for its keys-free system. In `scripts/upgrade-render-check.py`, accept the two ApplicationSet fields only if it flags them.
- The new unit test checks the label on each listed set, its absence on backup and engine, and the destination of a kustomize external with `envNamespace`.

**Done when:** the new unit test passes, and the existing gitops-app render tests (114–121, 201, 226, 228) pass.

## t3 — cluster render: gateway and pullSecret

**Files:** templates/cluster-gitops/scripts/render.py, tests/cplat/test_cluster_125_render.py, tests/cplat/test_227_problems.py, tests/cplat/test_227_layout.py, tests/cplat/test_201_render.py, tests/cplat/support_201.py
**Covers:** AC-249.1, AC-249.4, AC-249.5, AC-249.8
**Goal:** `cluster.yaml` and the exception files accept `gateway` and `pullSecret` (§1). The effective data, EXCEPTION lines, `external.yaml` and the pull-secret files follow (§2, §3).

**Implementation notes:**
- `KEYS` and `EXCEPTION_KEYS` follow the order in §1. The validation messages and their order are the §1 table. Use `parse_gateway(raw, file)` and `parse_pull(raw, file)`, each failing with `file`.
- The ESO check for `pullSecret` runs in `validate` (shared) and in `read_cluster_dir` (effective per cluster), as the store check does.
- `effective()` adds `gateway` and `pull_secret` per cluster. EXCEPTION lines go in the §2 order. `external_record` adds `gateway` only when it was declared, and its header comment does not change.
- `render_files` adds `pull_secret.manifests(pull, store_name, system_render.CREDENTIALS_IMAGE)` as `<tree>/operators/pull-secret.yaml` after the tree is rendered, also for kept clusters. Update the kustomization and drop `.gitkeep`, as `with_extras` does. Import `pull_secret` inside `render_files` only, never at module level (design decision).
- Add `--pull-secret <cluster>` (§2) to the flag parser and usage line.
- Update the existing tests that pin the old allowed-key lists (`UNKNOWN` and the exception list) to the new text. Behaviour does not change otherwise.

**Done when:** the AC-249.1, AC-249.4 (render part) and AC-249.8 acceptance tests pass. Rendering a repo without the new keys leaves every file byte-identical, and `render.py --render-cluster` still runs when `pull_secret.py` is missing next to it.

## t4 — cluster check: gateway and secret store

**Files:** templates/cluster-gitops/scripts/check.py
**Covers:** AC-249.3, AC-249.4, AC-249.8
**Goal:** `devbox run check` fails with one §4 line per environment whose system gateway or store differs from its cluster's.

**Implementation notes:**
- In `check_system`, compute `on_cluster` for the one-cluster case too (`eff["clusters"][0]`), so that each environment has a cluster entry with `gateway` and `store`.
- The gateway is compared when some non-external service in the environment has a truthy `sr.httproute(system["system"], sr.at(svc, env), env, system["cfg"])`. The store is compared when `external-secrets` is in `needs(system)[env]` and the kind is `ClusterSecretStore`. Defaults come from `sr.DEFAULT_GATEWAY` and the renderer's default store.
- Lines go after that environment's operator lines and count in `errors`. The AC-249.4 line comes from `render.validate`, which `main` already prints.

**Done when:** the AC-249.3, AC-249.4 and AC-249.8 acceptance tests pass, and the existing 125, 201 and 233 check tests pass.

## t5 — cluster-up without a hand-made pull secret

**Files:** templates/cluster-gitops/scripts/cluster-up.sh, tests/cplat/test_cluster_125_bootstrap.py
**Covers:** AC-249.7
**Goal:** `cluster-up` writes the token only into the default local store (§5). It creates no `ghcr-pull`, patches no ServiceAccount and never prints the token.

**Implementation notes:**
- Remove the namespace, Secret and ServiceAccount loop, and the now unused `envs` variable.
- The `--pull-secret "$want"` branch follows §5. Pass the token by process substitution only.
- `test_ac_125_15_cluster_up_builds_the_local_cluster_bootstraps_and_prints_the_urls` asserts the opposite now (AC-125.15 is replaced by AC-249.7). Change its pull-secret assertion to "no `docker-registry`, no `imagePullSecrets`" and retag the test to AC-249.7.

**Done when:** the AC-249.7 acceptance tests pass, the edited 125 bootstrap tests pass, and `bash -n` passes.

## t6 — /cluster:new flags

**Files:** scripts/cplat/clusterrepo.py, templates/cluster-gitops/copier.yml, templates/cluster-gitops/cluster.yaml.jinja, templates/cluster-gitops/CLAUDE.md.jinja, templates/cluster-gitops/README.md.jinja, plugins/cluster/commands/new.md, plugins/cluster/README.md, plugins/cluster/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, docs/rules/plugins/cluster/commands/new.yml, docs/rules/register.yml
**Covers:** AC-249.2
**Goal:** `/cluster:new <name> --gateway ns/name --secret-store s --pull-secret k [--pull-registry h]` asks nothing, and its first commit's `cluster.yaml` holds those values (§6).

**Implementation notes:**
- In `build_parser`, add `--gateway` (default `kube-system/traefik-gateway`), `--pull-secret` and `--pull-registry`. `_properties` checks them in the §6 order and always appends `gateway=…`.
- Add the copier questions `gateway`, `pull_secret` and `pull_registry`. `cluster.yaml.jinja` writes the §6 lines. Run the render task only when it can pass: it already runs when operators are set, and `pullSecret` requires `external-secrets` there.
- In `new.md`, update the usage line and add one sentence on the flags. Keep the prompt within `baseline.prompt_bytes`, or rebaseline per `docs/rules/README.md`. Add a register entry only if a new rule appears.
- Bump the cluster plugin to 1.9.0 in `plugin.json` and `marketplace.json`.
- The template's CLAUDE.md and README name `gateway` and `pullSecret` among the keys.

**Done when:** the AC-249.2 acceptance tests pass, the 125 and 201 `cluster new` tests pass, and `cplat platform rules check` and `devbox run validate` (marketplace) pass.

## t7 — doctor: pull secret rows

**Files:** scripts/cplat/doctor.py, tests/cplat/test_doctor_pull_secret.py
**Covers:** AC-249.6
**Goal:** `/platform:doctor` in a cluster repo lists each labelled namespace whose `<name>` Secret is hand-made, with the step to remove it (§7).

**Implementation notes:**
- Add `_pull_secret_rows(cluster_name, pull, ctx, suffix)` that makes the two kubectl calls of §7, reading metadata only through jsonpath.
- Call it from `check_clusters` per reachable cluster, and from the one-cluster path in `check_cluster`, with the pull secret read through the repo's `render.py` `effective()`. Load the module as `_effective_clusters` does, so that an unreadable `cluster.yaml` adds no row.
- The unit test fakes `run` and covers the conflict row, the OK row, the failure row, and that no `-o json`/`-o yaml` call on secrets is made.

**Done when:** the unit test and the AC-249.6 doctor acceptance tests pass, and the existing doctor tests pass.

## t8 — e2e on two clusters

**Files:** tests/e2e/clusters.sh
**Covers:** AC-249.5, AC-249.6
**Goal:** prove §9 on real k3d clusters with Argo CD: the namespace label, the synced Secret, the ServiceAccount attachment, the untouched hand-made Secret with its conflict label, and the removal.

**Implementation notes:**
- Extend the existing script's fixture and steps as §9 lists. Use `PULL_TOKEN=e2e-dummy-token`.
- Check the Secret with `jq -r '.data[".dockerconfigjson"]' | base64 -d | jq -e '.auths["ghcr.io"].auth'` piped to `/dev/null`, so that nothing is printed.
- Keep the 30-minute job timeout. The new waits are 10 and 5 minutes inside it.

**Done when:** `bash tests/e2e/clusters.sh` prints `E2E CLUSTERS OK` locally or in the `e2e-clusters` job.

## t9 — breaking fragments

**Files:** scripts/cplat/platrelease_changelog.py, scripts/cplat/house_rules.py, docs/changelog.d/README.md, CONTRIBUTING.md, CLAUDE.md, .github/PULL_REQUEST_TEMPLATE.md, tests/cplat/test_changelog_fragments_132.py, tests/cplat/test_150_pr_check.py
**Covers:** AC-249.9
**Goal:** `docs/changelog.d/<id>-<slug>.breaking.md` is a valid fragment, released under `### BREAKING` before Added (§8).

**Implementation notes:**
- Change `FRAGMENT_NAME`, `FORM` and `SECTIONS`, and add the title mapping `breaking` → `BREAKING` in `parse_fragment`.
- Every place that spells `<added|changed|fixed>` names the fourth kind: the house-rules hint, the fragments README, CONTRIBUTING, CLAUDE.md and the PR template.
- Add tests for the name, the assembly order and the release section. Update the two existing tests that pin the old `FORM` text.

**Done when:** the 132 and 150 tests pass with the new kind, and `cplat platform pr-check` accepts a `.breaking.md` fragment without a cause line.

## t10 — guide and release note

**Files:** docs/CLUSTERS.md, docs/changelog.d/249-cluster-gateway-pull-secret.breaking.md
**Covers:** AC-249.9
**Goal:** the cluster guide carries everything AC-249.9 lists, and the BREAKING fragment announces the change.

**Implementation notes:**
- In `docs/CLUSTERS.md`, add a section "Gateway, secret store and pull secret" covering:
  - `gateway` and `pullSecret`, with their defaults and per-cluster exceptions;
  - the credential: a token with only `read:packages` (today a classic personal access token, later the GitHub App of #1366), which the person stores in the cluster's secret store under `<key>` with `username` and `token`;
  - the AC-249.3 and AC-249.4 check lines, verbatim;
  - a subsection "Replace a hand-made pull secret" (the doctor row, deleting the Secret, the platform's Secret following);
  - a sentence that runners and cluster-wide services such as ai-ops stay hand-written extras.
- The fragment is one paragraph in the README's style. It tells cluster owners to add `pullSecret` and store the token before relying on it, and says that local `cluster-up` no longer creates `ghcr-pull` in each namespace. Links are relative from `docs/changelog.d/`.

**Done when:** the AC-249.9 acceptance tests that can pass before the release pass, and the Markdown link check and `scripts/check-docs.py` pass.
