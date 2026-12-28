---
spec_id: 226-the-gitops-render-writes-the-system
shape: platform
spec_hash: f083f16cff2f
summary: "render.py builds the schema 2 model document and writes it as ConfigMap ai-ops/ai-ops-model (key model.json) for each environment with an engine, one per cluster, synced by its own ApplicationSet; pins re-render it; check mode names the environment"
tasks:
  - id: t1
    title: "render.py builds the schema 2 model document (port of model.build + to_dict, SHAPE_OF table)"
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, scripts/cplat/model.py]
    covers: [AC-226.2, AC-226.6]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t2
    title: "Render the ai-ops-model ConfigMap, its ApplicationSet, size limit, stale engine dirs and check lines"
    files: [templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py]
    covers: [AC-226.1, AC-226.2, AC-226.3, AC-226.4, AC-226.5, AC-226.6, AC-226.7, AC-226.8]
    parallel_safe: false
    depends_on: [t1]
    done: true
  - id: t3
    title: "Pins carry the model change: pin.py writes engine/ after a pin, the dev rollback re-renders"
    files: [templates/gitops-app/scripts/pin.py, scripts/cplat/promote.py]
    covers: [AC-226.4]
    parallel_safe: false
    depends_on: [t2]
    done: true
  - id: t4
    title: "System ship refresh re-renders conflicts under applications/<s>/engine/"
    files: [scripts/cplat/appship_joint.py]
    covers: [AC-226.4]
    parallel_safe: true
    depends_on: []
    done: true
  - id: t5
    title: "Validate the engine tree, document the cluster model, changelog fragment"
    files: [templates/gitops-app/devbox.json, docs/autonomy.md, docs/changelog.d/226-ai-ops-model-configmap.added.md]
    covers: [AC-226.1]
    parallel_safe: true
    depends_on: []
    done: true
---

# Plan — 226 The gitops render writes the system model into the cluster for the ai-ops engine

The contract (paths, ConfigMap, ApplicationSet, check lines, error text) is in [design.md](design.md). Every change to `templates/gitops-app/scripts/render.py` is copied byte for byte to `templates/cluster-gitops/scripts/system_render.py` with `uv run scripts/sync-template-copies.py` in the same task, because `sync-template-copies.py --check` fails otherwise.

## t1 — render.py builds the schema 2 model document

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py, scripts/cplat/model.py
**Covers:** AC-226.2, AC-226.6
**Goal:** a pure `model_document(app_dir, doc, system, out) -> dict` in `render.py` that returns what `cplat model show --json` prints for the checkout once `out` (the files this render writes) is on disk. Nothing is written yet, so every render stays byte for byte the same.

**Implementation notes:**
- Port `model.build` and `Model.to_dict` (`scripts/cplat/model.py`) line by line over the raw, already validated `system.yaml` mapping. `_load_system` adds `"doc": doc` to its returned dict. Keep the same key names, list orders and `None`s: environments, components (`uses` without brokers and then the implicit brokers, `libraries`, `used_by`), apis (`broker` only for events), resources, instances, resource_instances (sizing per type, `version`, the broker view), relations.
- Autonomy: reuse the environment objects `autonomy_json` builds (`declared`, `effective`, `cap`, `paused`, `promotion` and the guardrails). Top level `autonomy: {"paused", "levels"}`. Instance `autonomy` as `{"max", "effective"}`, as `autonomy.instance` gives it.
- `SHAPE_OF`: a (type, lang) to shape id table for the pairs of `VALID_PAIRS` (`service/unknown` maps to `None`). Add a comment that `model.shape_for` is the source.
- `instances[].url`: port `model._url` with port `8088` for `.localhost` hosts, never reading `LOCAL_HTTP_PORT` (design.md, Decisions).
- `tag`: `pin_of` of the overlay kustomization text in `out` (`overlays/<env>/<c>/kustomization.yaml`). `pinned`: the image of the addon file in `out`, extracted as `model._rendered_image` does. The database file is `cluster.yaml`, or `cluster-g<n>.yaml` of the active cluster from `read_restore_state`.
- `scripts/cplat/model.py`: a one-line comment at `Model.to_dict` saying `render.py`'s `model_document` mirrors it and the spec 226 equality tests hold them equal. No behaviour change.
- Sync `system_render.py`.

**Done when:** `devbox run test-fast` passes and `sync-template-copies.py --check` is clean. A coder-local check, `model_document` of a rich fixture == `cplat model show --json` after a render, passes. The AC-226.2 and AC-226.6 acceptance tests read the ConfigMap, so they pass after t2.

## t2 — Render the ai-ops-model ConfigMap

**Files:** templates/gitops-app/scripts/render.py, templates/cluster-gitops/scripts/system_render.py
**Covers:** AC-226.1, AC-226.2, AC-226.3, AC-226.4, AC-226.5, AC-226.6, AC-226.7, AC-226.8
**Goal:** `render_app` writes `engine/<env>/configmap.yaml` and `kustomization.yaml` and the `<system>-engine-<env>` ApplicationSet for each owning environment, exactly as design.md's contract says. Check mode names the environment.

**Implementation notes:**
- Owners: environments with `env_conf["autonomy"][e]["engine"]` set, grouped by `cfg["cluster"].get(e)`. The first of each group in `ENVS` order owns it. Keep `engine` per environment in `cfg` (e.g. `cfg["engine"] = {env: url}`).
- At the end of `render_app` (after every other entry of `out`), build `model_json = json.dumps(model_document(...), indent=2, sort_keys=True) + "\n"`. When an owner exists and `len(model_json.encode()) > 1_000_000`, `fail("ai-ops-model: model.json is <n> bytes, at most 1000000 fit into a ConfigMap")`. That happens before `main` writes anything. Check the size only when some environment owns the ConfigMap.
- The ConfigMap's `data["model.json"]` is a `Literal(model_json)`, so `dump` writes `model.json: |  # pragma: allowlist secret`.
- Add the ApplicationSet docs after the backup ones (template `finalizers: [resources-finalizer.argocd.argoproj.io]`, destination namespace `ai-ops`, `CreateNamespace=true`). In the split form, leave the `<system>-engine-<env>` doc out of the `preserveResourcesOnDeletion` wrapping, but keep it in `applicationset-<env>.yaml`.
- `stale_paths`: the kind `engine` is handled per environment directory like `policies` and `backup`, without the whole-tree shortcut. In write mode, `main` removes an empty `engine/` after the deletes.
- `main`'s drift lines: a path under `applications/<s>/engine/<env>/` gets ` (ai-ops-model of <env>)`. A stale `engine/<env>` directory gets ` (stale, ai-ops-model of <env>)`. Every other line stays as it is.
- Module docstring: add the `applications/<system>/engine/<env>/` line next to `autonomy.json`.
- `/system:autonomy set|pause|resume` and the `system.yaml` commands already run `render.py` and commit everything under `applications/`. No change there (AC-226.4).
- Sync `system_render.py`.

**Done when:** the acceptance tests for AC-226.1, .2, .3, .5, .6, .7 and .8 pass, and so does the AC-226.4 part for `system.yaml` edits and `/system:autonomy`. The existing render suites (spec 124, 201 split form, 114) and `sync-template-copies.py --check` stay green.

## t3 — Pins carry the model change

**Files:** templates/gitops-app/scripts/pin.py, scripts/cplat/promote.py
**Covers:** AC-226.4
**Goal:** every pin commit (pin-dev, pin-staging, the system ship's `pin.py`, `/instance:promote` including the dev rollback) contains the matching `model.json`, and `render.py --check` passes on it.

**Implementation notes:**
- `pin.py`: after writing `newTag`, call `render.render_app(app_dir, render.answers())` once. Write each path that is under `app_dir / "engine"`, or (for an external component, as today) under the overlay directory, and whose content differs. Write no other file.
- `pin.py`: on `render.RenderError`, restore the overlay kustomization's previous text and return `fail(str(e))`. pin-dev then opens no PR.
- `promote.py` `_rollback_dev`: after `model.write_pin(...)`, run `gitops.render(repo)`. On a `PlatformError`, `gitops.discard_changes(repo)` and re-raise, like the forward promotion. The forward promotion already renders after its pin.
- Update the `pin.py` docstring: a pin also rewrites the engine model.

**Done when:** the AC-226.4 acceptance tests for `pin.py` (dev and staging) and for `cplat instance promote` (staging, prod and the dev rollback) pass. The spec 062, 069 and 124 rollback tests stay green.

## t4 — System ship refresh re-renders conflicts in engine/

**Files:** scripts/cplat/appship_joint.py
**Covers:** AC-226.4
**Goal:** a `compose/<spec>` refresh that conflicts in `applications/<s>/engine/` takes main's file and re-renders, as it does for overlays. It must not abort the merge.

**Implementation notes:**
- Add `engine/` to the alternatives of `GENERATED` (`applications/[^/]+/(?:…|engine/)`).

**Done when:** the spec 166 refresh tests stay green, and a refresh test with a conflicting `engine/dev/configmap.yaml` resolves by re-rendering.

## t5 — Validate the engine tree, docs, changelog

**Files:** templates/gitops-app/devbox.json, docs/autonomy.md, docs/changelog.d/226-ai-ops-model-configmap.added.md
**Covers:** AC-226.1
**Goal:** `devbox run validate` in a gitops repo builds and schema-checks the rendered ConfigMap like every other rendered file. The docs say how an engine reads the model in the cluster.

**Implementation notes:**
- `validate`: add `applications/*/engine/*/` to the `kustomize build` loop and `applications/*/engine/*/configmap.yaml` to the kubeconform file list. Keep the rest of the line as it is.
- `docs/autonomy.md`: a short section "The engine reads the model in the cluster". It covers the ConfigMap `ai-ops/ai-ops-model` with key `model.json` (the whole `cplat model show --json` document, references only, no secret values), when it is rendered (`engine` set, one per cluster, first in promotion order), that removing `engine` deletes it, the 1,000,000-byte limit, and the two-systems-per-cluster limit (#265/#268).
- The changelog fragment (Added) is one sentence in the style of `docs/changelog.d/README.md`.

**Done when:** `devbox run test-fast` (docs checks) passes, and `cplat platform pr-check` finds the fragment.
